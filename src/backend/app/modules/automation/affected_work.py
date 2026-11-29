"""Select current affected work from versioned operational facts."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from app.infrastructure.models import DomainEvent
from app.modules.auth.models import Account
from app.modules.organization.models import Team
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import (
    PlanCarryover,
    PlanVersion,
    TaskDependency,
    WorkTask,
)
from app.modules.workforce.models import WorkforceSkills

WORKFORCE_EVENTS = {"availability.changed", "skills.changed"}
MEMBERSHIP_EVENTS = {"membership.changed", "load.changed"}
RISK_EVENTS = {"ticket.priority_changed", "ticket.risk_changed", "ticket.sla_risk"}
TASK_EVENTS = {
    "task.progressed",
    "task.assigned",
    "task.assignment_automated",
    "task.assignment_overridden",
    "task.assignment_compensated",
    "task.assignment_lock_changed",
    "task.ready",
    "task.started",
    "task.blocked",
    "task.done",
    "task.completed",
    "task.cancelled",
    "task.resumed",
}


@dataclass(frozen=True)
class AffectedTask:
    id: UUID
    version: int
    ticket_id: UUID
    plan_id: UUID
    locked: bool
    status: str


RE_EVALUATION_EVENT = "automation.re_evaluation_requested"


def current_source_version(db: Session, event: DomainEvent) -> int | None:
    sources = {
        "workforce": WorkforceSkills,
        "account": Account,
        "team": Team,
        "ticket": Ticket,
        "work_task": WorkTask,
    }
    model = sources.get(event.aggregate_type)
    if model is None:
        return None
    row = db.get(
        model, event.aggregate_id, populate_existing=True, with_for_update=True
    )
    return (
        row.version
        if isinstance(row, (WorkforceSkills, Account, Team, Ticket, WorkTask))
        else None
    )


def affected_tasks(
    db: Session, event: DomainEvent, *, lock_source: bool = False
) -> tuple[AffectedTask, ...]:
    """Reject unsupported or stale facts before reading any affected plan."""
    aggregate = event.aggregate_id
    if event.schema_version != 1:
        return ()
    if event.aggregate_type == "workforce" and event.event_type in (
        WORKFORCE_EVENTS | {RE_EVALUATION_EVENT}
    ):
        profile = db.get(
            WorkforceSkills,
            aggregate,
            populate_existing=True,
            with_for_update=lock_source,
        )
        if profile is None or profile.version != event.aggregate_version:
            return ()
        predicate = WorkTask.assignee_id == aggregate
    elif event.aggregate_type == "account" and event.event_type in (
        MEMBERSHIP_EVENTS | {RE_EVALUATION_EVENT}
    ):
        account = db.get(
            Account, aggregate, populate_existing=True, with_for_update=lock_source
        )
        if account is None or account.version != event.aggregate_version:
            return ()
        predicate = WorkTask.assignee_id == aggregate
    elif event.aggregate_type == "team" and event.event_type in (
        MEMBERSHIP_EVENTS | {RE_EVALUATION_EVENT}
    ):
        team = db.get(
            Team, aggregate, populate_existing=True, with_for_update=lock_source
        )
        if team is None or team.version != event.aggregate_version:
            return ()
        predicate = WorkTask.team_id == aggregate
    elif event.aggregate_type == "ticket" and event.event_type in (
        RISK_EVENTS | {RE_EVALUATION_EVENT}
    ):
        ticket = db.get(
            Ticket, aggregate, populate_existing=True, with_for_update=lock_source
        )
        if ticket is None or ticket.version != event.aggregate_version:
            return ()
        predicate = Ticket.id == aggregate
    elif event.aggregate_type == "work_task" and event.event_type in (
        TASK_EVENTS | {RE_EVALUATION_EVENT}
    ):
        task = db.get(
            WorkTask, aggregate, populate_existing=True, with_for_update=lock_source
        )
        if task is None or task.version != event.aggregate_version:
            return ()
        successors = (
            select(TaskDependency.task_id)
            .where(TaskDependency.predecessor_id == aggregate)
            .cte("affected_successors", recursive=True)
        )
        successors = successors.union(
            select(TaskDependency.task_id).join(
                successors, TaskDependency.predecessor_id == successors.c.task_id
            )
        )
        predicate = or_(
            WorkTask.id == aggregate, WorkTask.id.in_(select(successors.c.task_id))
        )
        if task.assignee_id is not None:
            predicate = or_(
                predicate,
                (WorkTask.assignee_id == task.assignee_id)
                & (WorkTask.starts_at < task.ends_at)
                & (WorkTask.ends_at > task.starts_at),
            )
    else:
        return ()

    effective = aliased(PlanVersion)
    rows = db.execute(
        select(WorkTask, Ticket.id, effective.id)
        .join(PlanVersion, WorkTask.plan_version_id == PlanVersion.id)
        .join(Ticket, Ticket.id == PlanVersion.ticket_id)
        .join(
            effective,
            (effective.ticket_id == Ticket.id) & (effective.state == "Effective"),
        )
        .outerjoin(
            PlanCarryover,
            (PlanCarryover.plan_version_id == effective.id)
            & (PlanCarryover.task_id == WorkTask.id),
        )
        .where(
            predicate,
            Ticket.status.not_in(("Closed", "Cancelled")),
            WorkTask.status.not_in(("Done", "Cancelled")),
            WorkTask.team_id == Ticket.team_id,
            or_(effective.id == PlanVersion.id, PlanCarryover.task_id.is_not(None)),
        )
        .order_by(WorkTask.id)
    )
    return tuple(
        AffectedTask(
            task.id,
            task.version,
            ticket_id,
            plan_id,
            task.assignment_locked,
            task.status,
        )
        for task, ticket_id, plan_id in rows
    )
