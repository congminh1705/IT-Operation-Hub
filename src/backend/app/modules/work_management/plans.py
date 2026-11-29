from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import (
    Actor,
    SafeFacts,
    Target,
    enqueue_event,
    write_audit,
)
from app.modules.auth.models import Account
from app.modules.organization.containment import work_is_held
from app.modules.organization.models import Team
from app.modules.tickets.assignment import (
    MANAGEMENT,
    TicketCommandRejected,
    check_version,
    lock_ticket,
    require_ticket_not_held,
)
from app.modules.work_management.models import (
    PlanCarryover,
    PlanVersion,
    TaskAllocation,
    TaskDependency,
    WorkTask,
)
from app.modules.work_management.service import PlanDependencyInput, ordered_plan_nodes


class ReviewedTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    expectedVersion: int = Field(ge=1, strict=True)


class PlanActivation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_version_id: UUID
    expectedVersion: int = Field(ge=1, strict=True)
    expected_effective_version_id: UUID | None
    carryover: list[ReviewedTask] = Field(default_factory=list, max_length=1000)


def member_tasks(db: Session, version: PlanVersion) -> list[WorkTask]:
    carried = select(PlanCarryover.task_id).where(
        PlanCarryover.plan_version_id == version.id
    )
    return list(
        db.scalars(
            select(WorkTask)
            .where(
                or_(WorkTask.plan_version_id == version.id, WorkTask.id.in_(carried))
            )
            .order_by(WorkTask.id)
        )
    )


def validate_persisted_dag(db: Session, tasks: list[WorkTask]) -> None:
    ids = {task.id: index for index, task in enumerate(tasks)}
    edges = list(
        db.scalars(select(TaskDependency).where(TaskDependency.task_id.in_(ids)))
    )
    if any(edge.predecessor_id not in ids for edge in edges):
        raise TicketCommandRejected(409, "CARRYOVER_DEPENDENCIES_REQUIRED")
    ordered_plan_nodes(
        len(tasks),
        [
            PlanDependencyInput(
                task_index=ids[edge.task_id], predecessor_index=ids[edge.predecessor_id]
            )
            for edge in edges
        ],
    )
    for task in tasks:
        if (
            task.estimated_minutes <= 0
            or not any(character.isalnum() for character in task.effort_evidence_ref)
            or task.effort_evidence_version < 1
            or task.effort_verified_by is None
            or task.effort_verified_at is None
        ):
            raise TicketCommandRejected(409, "UNVERIFIED_EFFORT")


def activate_plan(
    db: Session, actor: Account, plan_id: UUID, body: PlanActivation, clock: Clock
) -> CommandResult:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    candidate = db.get(PlanVersion, body.plan_version_id)
    if candidate is None or candidate.plan_id != plan_id:
        raise TicketCommandRejected(404, "NOT_FOUND")
    ticket = lock_ticket(db, candidate.ticket_id)
    require_ticket_not_held(db, ticket.id)
    candidate = db.get(
        PlanVersion, candidate.id, with_for_update=True, populate_existing=True
    )
    assert candidate is not None
    check_version(ticket, body.expectedVersion)
    if candidate.source_ticket_version != ticket.version or candidate.state != "Draft":
        raise TicketCommandRejected(409, "STALE_PLAN")
    team = db.get(Team, ticket.team_id)
    if ticket.status in ("Closed", "Cancelled") or team is None or not team.active:
        raise TicketCommandRejected(409, "PLAN_UNAVAILABLE")
    effective = db.scalar(
        select(PlanVersion)
        .where(PlanVersion.ticket_id == ticket.id, PlanVersion.state == "Effective")
        .with_for_update()
    )
    if (effective.id if effective else None) != body.expected_effective_version_id:
        raise TicketCommandRejected(409, "STALE_EFFECTIVE_PLAN")
    old_tasks = member_tasks(db, effective) if effective else []
    old = {task.id: task for task in old_tasks}
    reviewed = {item.id: item.expectedVersion for item in body.carryover}
    if len(reviewed) != len(body.carryover) or not reviewed.keys() <= old.keys():
        raise TicketCommandRejected(422, "INVALID_CARRYOVER")
    if any(old[key].version != version for key, version in reviewed.items()):
        raise TicketCommandRejected(409, "STALE_CARRYOVER")
    allocated = set(
        db.scalars(
            select(TaskAllocation.task_id).where(
                TaskAllocation.task_id.in_(old), TaskAllocation.released_at.is_(None)
            )
        )
    )
    protected = {
        task.id
        for task in old_tasks
        if task.assignment_locked
        or task.status in ("In Progress", "Blocked")
        or task.id in allocated
    }
    if not protected <= reviewed.keys():
        raise TicketCommandRejected(409, "CARRYOVER_REQUIRED")
    tasks = member_tasks(db, candidate) + [old[key] for key in reviewed]
    if any(task.team_id != ticket.team_id for task in tasks):
        raise TicketCommandRejected(409, "TEAM_HANDOVER_REQUIRED")
    if any(work_is_held(db, "task", task.id) for task in tasks):
        raise TicketCommandRejected(409, "HANDOVER_PENDING")
    validate_persisted_dag(db, tasks)
    now = read_utc(clock)
    if effective:
        effective.state = "Superseded"
        db.flush()
    db.add_all(
        PlanCarryover(
            plan_version_id=candidate.id,
            task_id=key,
            reviewed_task_version=version,
            reviewed_by=actor.id,
        )
        for key, version in reviewed.items()
    )
    candidate.state = "Effective"
    ticket.version += 1
    source, target = Actor("user", actor.id), Target("work_plan", plan_id)
    before, after = (
        SafeFacts(version=body.expectedVersion),
        SafeFacts(version=ticket.version),
    )
    write_audit(
        db,
        actor=source,
        target=target,
        action="work_plan.activated",
        before=before,
        after=after,
        clock=lambda: now,
    )
    enqueue_event(
        db,
        actor=source,
        target=target,
        event_type="plan.activated",
        schema_version=1,
        aggregate_version=ticket.version,
        correlation_id=candidate.id,
        handlers=("work_management.plan_activated",),
        facts=after,
        clock=lambda: now,
    )
    return CommandResult(candidate.id, candidate.version)
