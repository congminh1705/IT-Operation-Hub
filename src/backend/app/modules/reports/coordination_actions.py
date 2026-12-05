"""Persisted approval, execution and first assignment facts."""

from collections import defaultdict
from datetime import datetime
from statistics import median
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.models import DomainEvent
from app.modules.auth.models import Account
from app.modules.automation.action_outcomes import AssignmentRefusal
from app.modules.automation.approvals import visible
from app.modules.automation.policies import PolicyEffect
from app.modules.automation.proposals import (
    ExceptionProposal,
    ExceptionSnapshot,
    lock_current_snapshot,
)
from app.modules.reports.tickets import ReportWindow
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import (
    PlanCarryover,
    PlanVersion,
    WorkPlan,
    WorkTask,
)

ASSIGNMENT_EVENTS = (
    "task.assigned",
    "task.assignment_automated",
    "task.assignment_overridden",
    "task.assignment_compensated",
)


class ApprovalFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    ticket_id: UUID
    decision_status: str
    execution_status: str
    current_pending: bool


class ApprovalSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_pending: int
    drafts: int
    decisions: dict[str, int]
    executions: dict[str, int]


class ActionFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    task_id: UUID
    at: datetime
    outcome: Literal["SUCCESS", "FAILURE", "CONFLICT"]
    source: Literal["POLICY_EFFECT", "APPROVED_ASSIGNMENT", "ASSIGNMENT_REFUSAL"]


class AssignmentFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: UUID
    created_at: datetime
    first_complete_assignment_at: datetime | None
    elapsed_seconds: float | None


class AssignmentSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    samples: int
    censored: int
    median_seconds: float | None
    p95_seconds: float | None


def approval_facts(
    db: Session,
    actor: Account,
    teams: frozenset[UUID],
    now: datetime,
) -> tuple[list[ApprovalFact], ApprovalSummary]:
    facts = []
    decisions: dict[str, int] = defaultdict(int)
    executions: dict[str, int] = defaultdict(int)
    rows = db.scalars(
        select(ExceptionProposal)
        .join(Ticket, Ticket.id == ExceptionProposal.ticket_id)
        .where(Ticket.team_id.in_(teams))
        .order_by(ExceptionProposal.created_at.desc(), ExceptionProposal.id)
    )
    for row in rows:
        snapshot = ExceptionSnapshot.model_validate(row.snapshot)
        if not visible(db, actor, snapshot):
            continue
        decision = row.decision_status
        if decision == "Pending":
            if row.expires_at <= now:
                decision = "Expired"
            else:
                try:
                    lock_current_snapshot(db, snapshot, now, lock=False)
                except TicketCommandRejected:
                    decision = "Superseded"
        decisions[decision] += 1
        if row.execution_status != "Pending":
            executions[row.execution_status] += 1
        facts.append(
            ApprovalFact(
                id=row.id,
                ticket_id=row.ticket_id,
                decision_status=decision,
                execution_status=row.execution_status,
                current_pending=decision == "Pending",
            )
        )
    drafts = db.scalars(
        select(PlanVersion.id)
        .join(Ticket, Ticket.id == PlanVersion.ticket_id)
        .where(PlanVersion.state == "Draft", Ticket.team_id.in_(teams))
    ).all()
    return facts, ApprovalSummary(
        current_pending=decisions["Pending"],
        drafts=len(drafts),
        decisions=dict(decisions),
        executions=dict(executions),
    )


def action_facts(
    db: Session,
    actor: Account,
    teams: frozenset[UUID],
    window: ReportWindow,
    now: datetime,
) -> list[ActionFact]:
    upper = min(window.end_before, now)
    committed = select(PolicyEffect.intent_id).where(
        PolicyEffect.committed_at.is_not(None),
        PolicyEffect.committed_at <= now,
    )
    facts: dict[UUID, ActionFact] = {}
    for row in db.scalars(
        select(AssignmentRefusal)
        .join(WorkTask, WorkTask.id == AssignmentRefusal.task_id)
        .join(PlanVersion, PlanVersion.id == WorkTask.plan_version_id)
        .join(Ticket, Ticket.id == PlanVersion.ticket_id)
        .where(
            AssignmentRefusal.team_id.in_(teams),
            Ticket.team_id.in_(teams),
            WorkTask.team_id.in_(teams),
            AssignmentRefusal.intent_id.not_in(committed),
            AssignmentRefusal.recorded_at >= window.start_at,
            AssignmentRefusal.recorded_at <= upper,
            AssignmentRefusal.recorded_at < window.end_before,
        )
    ):
        facts[row.intent_id] = ActionFact(
            id=row.intent_id,
            task_id=row.task_id,
            at=row.recorded_at,
            outcome="CONFLICT" if row.status in {"conflict", "stale"} else "FAILURE",
            source="ASSIGNMENT_REFUSAL",
        )
    for effect in db.scalars(
        select(PolicyEffect)
        .join(WorkTask, WorkTask.id == PolicyEffect.task_id)
        .join(PlanVersion, PlanVersion.id == WorkTask.plan_version_id)
        .join(Ticket, Ticket.id == PlanVersion.ticket_id)
        .where(
            Ticket.team_id.in_(teams),
            WorkTask.team_id.in_(teams),
            PolicyEffect.allowance == "assignment",
            PolicyEffect.committed_at >= window.start_at,
            PolicyEffect.committed_at <= upper,
            PolicyEffect.committed_at < window.end_before,
        )
        .order_by(PolicyEffect.committed_at, PolicyEffect.policy_id)
    ):
        assert effect.task_id is not None and effect.committed_at is not None
        facts.setdefault(
            effect.intent_id,
            ActionFact(
                id=effect.intent_id,
                task_id=effect.task_id,
                at=effect.committed_at,
                outcome="SUCCESS",
                source="POLICY_EFFECT",
            ),
        )
    for event in db.scalars(
        select(DomainEvent)
        .join(WorkTask, WorkTask.id == DomainEvent.aggregate_id)
        .join(PlanVersion, PlanVersion.id == WorkTask.plan_version_id)
        .join(Ticket, Ticket.id == PlanVersion.ticket_id)
        .where(
            Ticket.team_id.in_(teams),
            WorkTask.team_id.in_(teams),
            DomainEvent.aggregate_type == "work_task",
            DomainEvent.event_type == "task.assignment_overridden",
            DomainEvent.occurred_at >= window.start_at,
            DomainEvent.occurred_at <= upper,
            DomainEvent.occurred_at < window.end_before,
        )
        .order_by(DomainEvent.occurred_at, DomainEvent.id)
    ):
        reference = event.payload.get("approval_id")
        if not isinstance(reference, str):
            continue
        approval = db.get(ExceptionProposal, UUID(reference))
        if approval is None or not visible(
            db, actor, ExceptionSnapshot.model_validate(approval.snapshot)
        ):
            continue
        facts.setdefault(
            approval.id,
            ActionFact(
                id=approval.id,
                task_id=event.aggregate_id,
                at=event.occurred_at,
                outcome="SUCCESS",
                source="APPROVED_ASSIGNMENT",
            ),
        )
    return sorted(facts.values(), key=lambda row: (row.at, row.id), reverse=True)


def first_assignment(db: Session, ticket_id: UUID, now: datetime) -> datetime | None:
    activations = list(
        db.execute(
            select(DomainEvent.correlation_id, DomainEvent.occurred_at)
            .join(WorkPlan, WorkPlan.id == DomainEvent.aggregate_id)
            .where(
                WorkPlan.ticket_id == ticket_id,
                DomainEvent.aggregate_type == "work_plan",
                DomainEvent.event_type == "plan.activated",
                DomainEvent.occurred_at <= now,
            )
            .order_by(
                DomainEvent.occurred_at, DomainEvent.aggregate_version, DomainEvent.id
            )
        )
    )
    for index, (plan_id, activated) in enumerate(activations):
        end = activations[index + 1][1] if index + 1 < len(activations) else None
        tasks = set(
            db.scalars(select(WorkTask.id).where(WorkTask.plan_version_id == plan_id))
        )
        tasks.update(
            db.scalars(
                select(PlanCarryover.task_id).where(
                    PlanCarryover.plan_version_id == plan_id
                )
            )
        )
        if not tasks:
            continue
        query = select(DomainEvent).where(
            DomainEvent.aggregate_type == "work_task",
            DomainEvent.aggregate_id.in_(tasks),
            DomainEvent.event_type.in_(ASSIGNMENT_EVENTS),
            DomainEvent.occurred_at <= now,
        )
        if end is not None:
            query = query.where(DomainEvent.occurred_at < end)
        assigned: set[UUID] = set()
        for row in db.scalars(
            query.order_by(
                DomainEvent.occurred_at,
                DomainEvent.aggregate_version,
                DomainEvent.id,
            )
        ):
            if row.occurred_at >= activated and assigned == tasks:
                return activated
            if row.payload.get("assignee_id"):
                assigned.add(row.aggregate_id)
            else:
                assigned.discard(row.aggregate_id)
            if row.occurred_at >= activated and assigned == tasks:
                return row.occurred_at
        if assigned == tasks:
            return activated
    return None


def assignment_facts(
    db: Session,
    teams: frozenset[UUID],
    window: ReportWindow,
    now: datetime,
) -> tuple[list[AssignmentFact], AssignmentSummary]:
    facts = []
    samples = []
    for ticket in db.scalars(
        select(Ticket)
        .where(
            Ticket.team_id.in_(teams),
            Ticket.created_at >= window.start_at,
            Ticket.created_at < window.end_before,
            Ticket.created_at <= now,
            select(WorkPlan.id).where(WorkPlan.ticket_id == Ticket.id).exists(),
        )
        .order_by(Ticket.created_at.desc(), Ticket.id)
    ):
        first = first_assignment(db, ticket.id, now)
        elapsed = (
            (first - ticket.created_at).total_seconds() if first is not None else None
        )
        if elapsed is not None:
            samples.append(elapsed)
        facts.append(
            AssignmentFact(
                ticket_id=ticket.id,
                created_at=ticket.created_at,
                first_complete_assignment_at=first,
                elapsed_seconds=elapsed,
            )
        )
    samples.sort()
    count = len(samples)
    return facts, AssignmentSummary(
        samples=count,
        censored=len(facts) - count,
        median_seconds=median(samples) if count else None,
        p95_seconds=samples[(95 * count + 99) // 100 - 1] if count else None,
    )
