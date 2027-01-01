"""Persisted approval, execution and first assignment facts."""

from collections import defaultdict
from datetime import datetime
from itertools import batched
from statistics import median
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.models import DomainEvent
from app.modules.automation.action_outcomes import AssignmentRefusal
from app.modules.automation.policies import (
    AutomationPolicy,
    PolicyEffect,
    PolicyScope,
    live_grant,
)
from app.modules.automation.proposals import (
    ExceptionProposal,
    ExceptionSnapshot,
    validate_snapshot,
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
from app.modules.workforce.models import WorkforceSkills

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


def visible_snapshots(
    db: Session, proposals: list[ExceptionProposal], allowed_teams: frozenset[UUID]
) -> dict[UUID, ExceptionSnapshot]:
    """Apply the full management scope to all three teams, independent of report filters."""
    snapshots = {
        row.id: ExceptionSnapshot.model_validate(row.snapshot) for row in proposals
    }
    ticket_ids = {snap.ticket.id for snap in snapshots.values()}
    teams = {
        key: team
        for ids in batched(ticket_ids, 1000)
        for key, team in db.execute(
            select(Ticket.id, Ticket.team_id).where(Ticket.id.in_(ids))
        )
    }
    return {
        key: snap
        for key, snap in snapshots.items()
        if teams.get(snap.ticket.id) in allowed_teams
        and snap.before.team_id in allowed_teams
        and snap.proposed.team_id in allowed_teams
    }


def current_pending(
    db: Session, pending: dict[UUID, ExceptionSnapshot], now: datetime
) -> set[UUID]:
    """Read versions once per batch, caching grant checks only within this report."""
    current: set[UUID] = set()
    grants: dict[UUID, bool] = {}

    def granted(policy: AutomationPolicy, scope: PolicyScope) -> bool:
        if policy.id not in grants:
            grants[policy.id] = live_grant(db, policy, scope, now)
        return grants[policy.id]

    for keys in batched(pending, 250):
        snapshots = [pending[key] for key in keys]
        policies = {
            p.id: p
            for p in db.scalars(
                select(AutomationPolicy).where(
                    AutomationPolicy.id.in_([s.policy.id for s in snapshots])
                )
            )
        }
        tickets = {
            t.id: t
            for t in db.scalars(
                select(Ticket).where(Ticket.id.in_([s.ticket.id for s in snapshots]))
            )
        }
        plans = {
            p.id: p
            for p in db.scalars(
                select(PlanVersion).where(
                    PlanVersion.id.in_([s.plan.id for s in snapshots])
                )
            )
        }
        tasks = {
            t.id: t
            for t in db.scalars(
                select(WorkTask).where(WorkTask.id.in_([s.task.id for s in snapshots]))
            )
        }
        links = {
            (plan, task)
            for plan, task in db.execute(
                select(PlanCarryover.plan_version_id, PlanCarryover.task_id).where(
                    PlanCarryover.plan_version_id.in_(plans.keys()),
                    PlanCarryover.task_id.in_(tasks.keys()),
                )
            )
        }
        people = {ref.id for snap in snapshots for ref in snap.workforce}
        versions = {
            account: version
            for ids in batched(people, 1000)
            for account, version in db.execute(
                select(WorkforceSkills.account_id, WorkforceSkills.version).where(
                    WorkforceSkills.account_id.in_(ids)
                )
            )
        }

        def carried(
            plan: UUID, task: UUID, edges: set[tuple[UUID, UUID]] = links
        ) -> bool:
            return (plan, task) in edges

        def workforce(
            expected: dict[UUID, int], known: dict[UUID, int] = versions
        ) -> dict[UUID, int]:
            return {key: known[key] for key in expected if key in known}

        for key, snap in zip(keys, snapshots, strict=True):
            try:
                validate_snapshot(
                    snap,
                    policies.get(snap.policy.id),
                    tickets.get(snap.ticket.id),
                    plans.get(snap.plan.id),
                    tasks.get(snap.task.id),
                    carried,
                    granted,
                    workforce,
                )
            except TicketCommandRejected:
                continue
            current.add(key)
    return current


def approval_facts(
    db: Session,
    allowed_teams: frozenset[UUID],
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
    proposals = list(rows)
    readable = visible_snapshots(db, proposals, allowed_teams)
    current = current_pending(
        db,
        {
            row.id: readable[row.id]
            for row in proposals
            if row.id in readable
            and row.decision_status == "Pending"
            and row.expires_at > now
        },
        now,
    )
    for row in proposals:
        snapshot = readable.get(row.id)
        if snapshot is None:
            continue
        decision = row.decision_status
        if decision == "Pending":
            if row.expires_at <= now:
                decision = "Expired"
            elif row.id not in current:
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
    allowed_teams: frozenset[UUID],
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
    overrides: list[tuple[DomainEvent, UUID]] = []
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
        overrides.append((event, UUID(reference)))
    approvals = [
        proposal
        for ids in batched({key for _, key in overrides}, 1000)
        for proposal in db.scalars(
            select(ExceptionProposal).where(ExceptionProposal.id.in_(ids))
        )
    ]
    readable = visible_snapshots(db, approvals, allowed_teams)
    for event, approval_id in overrides:
        if approval_id not in readable:
            continue
        facts.setdefault(
            approval_id,
            ActionFact(
                id=approval_id,
                task_id=event.aggregate_id,
                at=event.occurred_at,
                outcome="SUCCESS",
                source="APPROVED_ASSIGNMENT",
            ),
        )
    return sorted(facts.values(), key=lambda row: (row.at, row.id), reverse=True)


def first_assignments(
    db: Session, ticket_ids: tuple[UUID, ...], now: datetime
) -> dict[UUID, datetime]:
    """Reconstruct activation intervals from a bounded batch of scoped tickets."""
    activations: dict[UUID, list[tuple[UUID, datetime]]] = defaultdict(list)
    plans: set[UUID] = set()
    for ticket_id, plan_id, activated in db.execute(
        select(WorkPlan.ticket_id, DomainEvent.correlation_id, DomainEvent.occurred_at)
        .join(WorkPlan, WorkPlan.id == DomainEvent.aggregate_id)
        .where(
            WorkPlan.ticket_id.in_(ticket_ids),
            DomainEvent.aggregate_type == "work_plan",
            DomainEvent.event_type == "plan.activated",
            DomainEvent.occurred_at <= now,
        )
        .order_by(
            DomainEvent.occurred_at, DomainEvent.aggregate_version, DomainEvent.id
        )
    ):
        activations[ticket_id].append((plan_id, activated))
        plans.add(plan_id)
    members: dict[UUID, set[UUID]] = defaultdict(set)
    for plan_batch in batched(plans, 1000):
        direct = select(WorkTask.plan_version_id, WorkTask.id).where(
            WorkTask.plan_version_id.in_(plan_batch)
        )
        carried = select(PlanCarryover.plan_version_id, PlanCarryover.task_id).where(
            PlanCarryover.plan_version_id.in_(plan_batch)
        )
        for version_id, task_id in db.execute(direct.union_all(carried)):
            members[version_id].add(task_id)
    histories: dict[UUID, list[DomainEvent]] = defaultdict(list)
    for task_batch in batched(set().union(*members.values()), 1000):
        for event in db.scalars(
            select(DomainEvent).where(
                DomainEvent.aggregate_type == "work_task",
                DomainEvent.aggregate_id.in_(task_batch),
                DomainEvent.event_type.in_(ASSIGNMENT_EVENTS),
                DomainEvent.occurred_at <= now,
            )
        ):
            histories[event.aggregate_id].append(event)
    result: dict[UUID, datetime] = {}
    for key, versions in activations.items():
        for index, (version_id, activated) in enumerate(versions):
            end = versions[index + 1][1] if index + 1 < len(versions) else None
            tasks = members[version_id]
            if not tasks:
                continue
            events = sorted(
                (
                    e
                    for task in tasks
                    for e in histories[task]
                    if end is None or e.occurred_at < end
                ),
                key=lambda e: (e.occurred_at, e.aggregate_version, e.id),
            )
            first = first_complete(tasks, events, activated)
            if first is not None:
                result[key] = first
                break
    return result


def first_complete(
    tasks: set[UUID], events: list[DomainEvent], activated: datetime
) -> datetime | None:
    """Carry forward assignments made before activation, including later revocations."""
    assigned: set[UUID] = set()
    for row in events:
        if row.occurred_at >= activated and assigned == tasks:
            return activated
        if row.payload.get("assignee_id"):
            assigned.add(row.aggregate_id)
        else:
            assigned.discard(row.aggregate_id)
        if row.occurred_at >= activated and assigned == tasks:
            return row.occurred_at
    return activated if assigned == tasks else None


def assignment_facts(
    db: Session,
    teams: frozenset[UUID],
    window: ReportWindow,
    now: datetime,
) -> tuple[list[AssignmentFact], AssignmentSummary]:
    facts = []
    samples = []
    tickets = db.execute(
        select(Ticket.id, Ticket.created_at)
        .where(
            Ticket.team_id.in_(teams),
            Ticket.created_at >= window.start_at,
            Ticket.created_at < window.end_before,
            Ticket.created_at <= now,
            select(WorkPlan.id).where(WorkPlan.ticket_id == Ticket.id).exists(),
        )
        .order_by(Ticket.created_at.desc(), Ticket.id)
    )
    for batch in tickets.partitions(250):
        completions = first_assignments(db, tuple(t.id for t in batch), now)
        for ticket in batch:
            first = completions.get(ticket.id)
            elapsed = (
                (first - ticket.created_at).total_seconds()
                if first is not None
                else None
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
