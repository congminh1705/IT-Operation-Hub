"""Read a detached assignment proposal for a deterministic command."""

from collections.abc import Callable
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult, run_idempotent
from app.infrastructure.database import Database
from app.modules.auth.models import Account
from app.modules.automation.policies import (
    AutomationPolicy,
    PolicyScope,
    Priority,
    authority,
    commit_policy_effect,
    live_grant,
)
from app.modules.organization.team_scope import lock_team_configuration
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.allocation import (
    AssignmentOrigin,
    TaskAssignment,
    assign_task,
)
from app.modules.work_management.feasibility import WorkAction, propose_allocation
from app.modules.work_management.models import PlanCarryover, PlanVersion, WorkTask
from app.modules.work_management.service import task_query
from app.modules.workforce.calendar import Interval

type AssignmentAction = Literal["assign", "reassign"]


class AssignmentSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    actor_id: UUID
    task_id: UUID
    task_version: int
    ticket_id: UUID
    ticket_version: int
    plan_id: UUID
    plan_version: int
    workflow_id: UUID
    policy_id: UUID
    policy_version: int
    team_id: UUID
    priority: Priority
    action: AssignmentAction
    work_kind: WorkAction
    candidate_id: UUID
    workforce_version: int
    slots: tuple[Interval, ...]


def scoped_actor(
    db: Session, actor_id: UUID, task_id: UUID
) -> tuple[Account, WorkTask]:
    actor = db.get(Account, actor_id, populate_existing=True)
    if actor is None or not actor.active or actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    task = db.scalar(task_query(db, actor).where(WorkTask.id == task_id))
    if task is None or not authority(db, actor, [task.team_id]):
        raise TicketCommandRejected(403, "FORBIDDEN")
    return actor, task


def read_snapshot(
    db: Session,
    *,
    actor_id: UUID,
    task_id: UUID,
    policy_id: UUID,
    candidate_id: UUID,
    work_kind: WorkAction,
    clock: Clock,
) -> AssignmentSnapshot:
    _, task = scoped_actor(db, actor_id, task_id)
    origin = db.get_one(PlanVersion, task.plan_version_id)
    ticket = db.get_one(Ticket, origin.ticket_id)
    plan = db.scalar(
        select(PlanVersion).where(
            PlanVersion.ticket_id == ticket.id, PlanVersion.state == "Effective"
        )
    )
    if (
        plan is None
        or ticket.status in {"Closed", "Cancelled"}
        or ticket.team_id != task.team_id
        or (plan.id != origin.id and db.get(PlanCarryover, (plan.id, task.id)) is None)
    ):
        raise TicketCommandRejected(409, "STALE_EXECUTION_SNAPSHOT")
    policy = db.get(AutomationPolicy, policy_id)
    now = read_utc(clock)
    action: AssignmentAction = "assign" if task.assignee_id is None else "reassign"
    if policy is None or policy.workflow_version_id != plan.workflow_version_id:
        raise TicketCommandRejected(403, "EXECUTION_POLICY_UNAVAILABLE")
    scope = PolicyScope.model_validate(policy.scope)
    if (
        task.team_id not in scope.team_ids
        or ticket.priority not in scope.priorities
        or action not in scope.actions
        or scope.assignment_limit == 0
        or not live_grant(db, policy, scope, now)
    ):
        raise TicketCommandRejected(403, "EXECUTION_POLICY_UNAVAILABLE")
    candidate = db.get(Account, candidate_id)
    if candidate is None:
        raise TicketCommandRejected(409, "INELIGIBLE_CANDIDATE")
    allocation = propose_allocation(db, task, candidate, work_kind, now)
    return AssignmentSnapshot(
        actor_id=actor_id,
        task_id=task.id,
        task_version=task.version,
        ticket_id=ticket.id,
        ticket_version=ticket.version,
        plan_id=plan.id,
        plan_version=plan.version,
        workflow_id=policy.workflow_version_id,
        policy_id=policy.id,
        policy_version=policy.version,
        team_id=task.team_id,
        priority=ticket.priority,
        action=action,
        work_kind=work_kind,
        candidate_id=candidate.id,
        workforce_version=allocation.workforce_version,
        slots=tuple(allocation.allocations),
    )


def prepare_assignment(
    database: Database,
    *,
    actor_id: UUID,
    task_id: UUID,
    policy_id: UUID,
    candidate_id: UUID,
    work_kind: WorkAction,
    clock: Clock,
) -> AssignmentSnapshot:
    with database.session() as db:
        return read_snapshot(
            db,
            actor_id=actor_id,
            task_id=task_id,
            policy_id=policy_id,
            candidate_id=candidate_id,
            work_kind=work_kind,
            clock=clock,
        )


def revalidate_assignment(
    db: Session,
    snapshot: AssignmentSnapshot,
    clock: Clock,
) -> Account:
    actor, task = scoped_actor(db, snapshot.actor_id, snapshot.task_id)
    if snapshot.task_version != task.version:
        raise TicketCommandRejected(409, "STALE_EXECUTION_SNAPSHOT")
    current = read_snapshot(
        db,
        actor_id=snapshot.actor_id,
        task_id=snapshot.task_id,
        policy_id=snapshot.policy_id,
        candidate_id=snapshot.candidate_id,
        work_kind=snapshot.work_kind,
        clock=clock,
    )
    if current != snapshot:
        raise TicketCommandRejected(409, "STALE_EXECUTION_SNAPSHOT")
    return actor


def execute_assignment(
    database: Database,
    intent_id: UUID,
    snapshot: AssignmentSnapshot,
    clock: Clock,
    *,
    source_current: Callable[[Session], bool] | None = None,
    source_event_id: UUID | None = None,
) -> CommandResult:
    """Execute a server-owned, actor-scoped intent or return its committed result."""

    def authorize(db: Session, replay: CommandResult | None) -> None:
        lock_team_configuration(db)
        if replay is not None and replay.id != snapshot.task_id:
            raise TicketCommandRejected(403, "FORBIDDEN")
        scoped_actor(db, snapshot.actor_id, snapshot.task_id)

    def execute(db: Session) -> CommandResult:
        now = read_utc(clock)
        revalidate_assignment(db, snapshot, lambda: now)
        result: CommandResult | None = None

        def apply(session: Session) -> None:
            nonlocal result
            session.expire_all()
            if source_current is not None and not source_current(session):
                raise TicketCommandRejected(409, "STALE_EXECUTION_SNAPSHOT")
            actor = revalidate_assignment(session, snapshot, lambda: now)
            result = assign_task(
                session,
                actor,
                snapshot.task_id,
                TaskAssignment(
                    expectedVersion=snapshot.task_version,
                    assignee_id=snapshot.candidate_id,
                    team_id=snapshot.team_id,
                    expected_workforce_version=snapshot.workforce_version,
                    reason="Validated automation allocation",
                    allocations=list(snapshot.slots),
                ),
                lambda: now,
                automated=True,
                origin=AssignmentOrigin(
                    snapshot.policy_id,
                    snapshot.policy_version,
                    session.get_one(AutomationPolicy, snapshot.policy_id).grantor_id,
                    source_event_id,
                ),
            )

        applied = commit_policy_effect(
            db,
            snapshot.policy_id,
            intent_id,
            snapshot.policy_version,
            snapshot.workflow_id,
            snapshot.team_id,
            snapshot.priority,
            snapshot.action,
            lambda: now,
            apply,
            task_id=snapshot.task_id,
            expected_task_version=snapshot.task_version,
        )
        if not applied or result is None:
            raise TicketCommandRejected(409, "EXECUTION_POLICY_CONFLICT")
        return result

    return run_idempotent(
        database,
        actor_id=snapshot.actor_id,
        operation="automation.assignment",
        key=str(intent_id),
        payload=snapshot.model_dump(mode="json"),
        authorize=authorize,
        execute=execute,
        clock=clock,
    )
