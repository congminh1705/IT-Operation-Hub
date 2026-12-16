"""Project scoped automation activity from committed outbox and action facts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import String, and_, false, func, or_, select, true
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.infrastructure.models import DomainEvent, OutboxDelivery
from app.modules.auth.models import Account
from app.modules.automation.approvals import visible as approval_visible
from app.modules.automation.proposals import ExceptionProposal, ExceptionSnapshot
from app.modules.organization.models import Team, TeamMember
from app.modules.organization.team_scope import effective_team_ids
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import PlanVersion, WorkTask

RUN_PURPOSES = (
    "automation.affected_work",
    "workforce.affected_work",
    "work_management.affected_work",
)
ACTION_STATES = {
    "task.assignment_automated": "Succeeded",
    "automation.deadline_reminder_requested": "Queued",
    "automation.exception_review_requested": "AwaitingApproval",
}
SAFE_ERRORS = {
    "broker_unavailable",
    "lease_expired",
    "consumer_failed",
    "consumer_transient",
}


class RunAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    target_id: UUID
    type: str
    execution_status: str
    error_code: str | None = None
    policy_id: UUID | None = None
    policy_version: int | None = None
    grantor_id: UUID | None = None


class RunApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    decision_status: str
    execution_status: str


class RunView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    version: int
    event_id: UUID
    event_type: str
    occurred_at: datetime
    status: str
    source_versions: dict[UUID, int]
    actions: list[RunAction]
    approvals: list[RunApproval]
    action_count: int
    error_code: str | None = None
    usage_cost_usd: float | None = None


class RunViewPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RunView]
    total: int
    page: int
    page_size: int


def event_scope(db: Session, actor: Account) -> ColumnElement[bool]:
    if not actor.active or actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    if actor.role == "ADMIN":
        return true()
    teams = effective_team_ids(db, actor.id)
    if not teams:
        return false()
    ticket = select(Ticket.id).where(
        Ticket.id == DomainEvent.aggregate_id, Ticket.team_id.in_(teams)
    )
    task = (
        select(WorkTask.id)
        .join(PlanVersion, PlanVersion.id == WorkTask.plan_version_id)
        .join(Ticket, Ticket.id == PlanVersion.ticket_id)
        .where(
            WorkTask.id == DomainEvent.aggregate_id,
            WorkTask.team_id.in_(teams),
            Ticket.team_id.in_(teams),
        )
    )
    memberships = (
        select(TeamMember.team_id)
        .join(Team, Team.id == TeamMember.team_id)
        .where(
            TeamMember.account_id == DomainEvent.aggregate_id,
            TeamMember.active.is_(True),
            Team.active.is_(True),
        )
    )
    return or_(
        and_(DomainEvent.aggregate_type == "ticket", ticket.exists()),
        and_(DomainEvent.aggregate_type == "work_task", task.exists()),
        and_(DomainEvent.aggregate_type == "team", DomainEvent.aggregate_id.in_(teams)),
        and_(
            DomainEvent.aggregate_type.in_(("workforce", "account")),
            memberships.where(TeamMember.team_id.in_(teams)).exists(),
            ~memberships.where(TeamMember.team_id.not_in(teams)).exists(),
        ),
    )


def run_version(row: OutboxDelivery) -> int:
    phase = (
        3
        if row.delivered_at is not None or row.dead_at is not None
        else 1
        if row.lease_until
        else 2
    )
    return 1 + row.attempt * 4 + row.redrive_count * 4 + phase


def projection(
    db: Session, actor: Account, row: OutboxDelivery, event: DomainEvent
) -> RunView:
    predicate = (
        DomainEvent.causation_id == event.id,
        DomainEvent.event_type.in_(ACTION_STATES),
        event_scope(db, actor),
    )
    action_count = (
        db.scalar(select(func.count()).select_from(DomainEvent).where(*predicate)) or 0
    )
    actions = [
        action_projection(action)
        for action in db.scalars(
            select(DomainEvent)
            .where(*predicate)
            .order_by(DomainEvent.occurred_at, DomainEvent.id)
            .limit(100)
        )
    ]
    approvals: list[RunApproval] = []
    # Several triggers can point to the same immutable review snapshot.
    review_ids = (
        select(OutboxDelivery.effect["proposal_id"].as_string())
        .join(DomainEvent)
        .where(
            DomainEvent.causation_id == event.id,
            OutboxDelivery.handler_purpose == "automation.exception_review",
            OutboxDelivery.delivered_at.is_not(None),
        )
    )
    linked = db.scalars(
        select(ExceptionProposal)
        .where(
            or_(
                ExceptionProposal.snapshot["sources"].contains([{"id": str(event.id)}]),
                ExceptionProposal.id.cast(String).in_(review_ids),
            )
        )
        .order_by(ExceptionProposal.created_at, ExceptionProposal.id)
    )
    for proposal in linked:
        snapshot = ExceptionSnapshot.model_validate(proposal.snapshot)
        if approval_visible(db, actor, snapshot):
            approvals.append(
                RunApproval(
                    id=proposal.id,
                    decision_status=proposal.decision_status,
                    execution_status=proposal.execution_status,
                )
            )
        if len(approvals) >= 100:
            break
    status = "Queued"
    if row.delivered_at is not None:
        status = "Processed"
    elif row.dead_at is not None:
        status = "Failed"
    elif row.lease_until is not None:
        status = "Claimed"
    elif row.attempt:
        status = "RetryScheduled"
    return RunView(
        id=row.id,
        version=run_version(row),
        event_id=event.id,
        event_type=event.event_type,
        occurred_at=event.occurred_at,
        status=status,
        source_versions={event.aggregate_id: event.aggregate_version},
        actions=actions,
        approvals=approvals,
        action_count=action_count,
        error_code=row.failure_code
        if status != "Processed" and row.failure_code in SAFE_ERRORS
        else None,
    )


def optional_uuid(value: object) -> UUID | None:
    if not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def action_projection(event: DomainEvent) -> RunAction:
    policy = event.payload.get("policy_id")
    grantor = event.payload.get("grantor_id")
    version = event.payload.get("policy_version")
    return RunAction(
        id=event.id,
        target_id=event.aggregate_id,
        type=event.event_type,
        execution_status=ACTION_STATES[event.event_type],
        policy_id=optional_uuid(policy),
        grantor_id=optional_uuid(grantor),
        policy_version=version if type(version) is int else None,
    )


def get_run(db: Session, actor: Account, run_id: UUID) -> RunView:
    row = db.execute(
        select(OutboxDelivery, DomainEvent)
        .join(DomainEvent)
        .where(
            OutboxDelivery.id == run_id,
            OutboxDelivery.handler_purpose.in_(RUN_PURPOSES),
            event_scope(db, actor),
        )
    ).one_or_none()
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return projection(db, actor, *row)


def list_runs(db: Session, actor: Account, page: int, page_size: int) -> RunViewPage:
    rows = (
        select(OutboxDelivery, DomainEvent)
        .join(DomainEvent)
        .where(OutboxDelivery.handler_purpose.in_(RUN_PURPOSES), event_scope(db, actor))
    )
    total = db.scalar(select(func.count()).select_from(rows.subquery())) or 0
    items = db.execute(
        rows.order_by(DomainEvent.occurred_at.desc(), OutboxDelivery.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return RunViewPage(
        items=[projection(db, actor, delivery, event) for delivery, event in items],
        total=total,
        page=page,
        page_size=page_size,
    )
