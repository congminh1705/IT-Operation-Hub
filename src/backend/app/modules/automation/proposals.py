from collections.abc import Callable

"""Immutable exception evidence and independent lifecycle fields."""

from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc, utc_now
from app.infrastructure.models import Base
from app.modules.automation.policies import AutomationPolicy, PolicyScope, live_grant
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import PlanCarryover, PlanVersion, WorkTask
from app.modules.workforce.calendar import Interval
from app.modules.workforce.models import WorkforceSkills

type PositiveVersion = Annotated[int, Field(gt=0)]
type EvidenceText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


class VersionReference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    version: PositiveVersion


class Impact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    assignee_id: UUID | None
    minutes: Annotated[int, Field(ge=0)]
    team_id: UUID


class ExceptionSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ticket: VersionReference
    plan: VersionReference
    task: VersionReference
    policy: VersionReference
    workforce: Annotated[tuple[VersionReference, ...], Field(min_length=1)]
    sources: Annotated[tuple[VersionReference, ...], Field(min_length=1)]
    before: Impact
    proposed: Impact
    proposed_slots: tuple[Interval, ...] = ()
    reason: Literal["capacity", "schedule", "assignment", "commitment"]
    impact_summary: EvidenceText


class ExceptionProposal(Base):
    __tablename__ = "exception_proposal"
    __table_args__ = (
        CheckConstraint(
            "expires_at > created_at", name="ck_exception_proposal_lifetime"
        ),
        CheckConstraint(
            "decision_status IN ('Pending','Approved','Rejected','Expired','Superseded')",
            name="ck_exception_proposal_decision",
        ),
        CheckConstraint(
            "execution_status IN ('Pending','Running','Succeeded','Failed','Conflict')",
            name="ck_exception_proposal_execution",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    ticket_id: Mapped[UUID] = mapped_column(ForeignKey("ticket.id"), index=True)
    snapshot: Mapped[dict[str, object]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int]
    decision_status: Mapped[str] = mapped_column(String(20))
    execution_status: Mapped[str] = mapped_column(String(20))
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("auth_account.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(String(500))


def lock_current_snapshot(
    session: Session, snapshot: ExceptionSnapshot, now: datetime, *, lock: bool = True
) -> tuple[AutomationPolicy, WorkTask]:
    policy = session.get(
        AutomationPolicy,
        snapshot.policy.id,
        with_for_update=lock,
        populate_existing=True,
    )
    ticket = session.get(
        Ticket, snapshot.ticket.id, with_for_update=lock, populate_existing=True
    )
    plan = session.get(
        PlanVersion, snapshot.plan.id, with_for_update=lock, populate_existing=True
    )
    task = session.get(
        WorkTask, snapshot.task.id, with_for_update=lock, populate_existing=True
    )

    def versions(expected: dict[UUID, int]) -> dict[UUID, int]:
        workforce = (
            select(WorkforceSkills)
            .where(WorkforceSkills.account_id.in_(expected))
            .order_by(WorkforceSkills.account_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            workforce = workforce.with_for_update()
        return {row.account_id: row.version for row in session.scalars(workforce)}

    return validate_snapshot(
        snapshot,
        policy,
        ticket,
        plan,
        task,
        lambda plan_id, task_id: (
            session.get(PlanCarryover, (plan_id, task_id)) is not None
        ),
        lambda policy, scope: live_grant(session, policy, scope, now),
        versions,
    )


def validate_snapshot(
    snapshot: ExceptionSnapshot,
    policy: AutomationPolicy | None,
    ticket: Ticket | None,
    plan: PlanVersion | None,
    task: WorkTask | None,
    carried: Callable[[UUID, UUID], bool],
    granted: Callable[[AutomationPolicy, PolicyScope], bool],
    versions: Callable[[dict[UUID, int]], dict[UUID, int]],
) -> tuple[AutomationPolicy, WorkTask]:
    """Share snapshot rules while retaining command lock order and report batching."""
    if (
        policy is None
        or policy.version != snapshot.policy.version
        or ticket is None
        or ticket.version != snapshot.ticket.version
        or ticket.status in {"Closed", "Cancelled"}
        or plan is None
        or plan.version != snapshot.plan.version
        or plan.ticket_id != ticket.id
        or plan.state != "Effective"
        or plan.workflow_version_id != policy.workflow_version_id
        or task is None
        or task.version != snapshot.task.version
        or task.status in {"Done", "Cancelled"}
    ):
        raise TicketCommandRejected(409, "STALE_APPROVAL_SNAPSHOT")
    if task.plan_version_id != plan.id and not carried(plan.id, task.id):
        raise TicketCommandRejected(409, "STALE_APPROVAL_SNAPSHOT")
    scope = PolicyScope.model_validate(policy.scope)
    teams = {ticket.team_id, task.team_id, snapshot.proposed.team_id}
    if (
        not teams <= set(scope.team_ids)
        or ticket.priority not in scope.priorities
        or not set(scope.actions) & {"assign", "reassign"}
        or not granted(policy, scope)
    ):
        raise TicketCommandRejected(409, "APPROVAL_POLICY_UNAVAILABLE")
    if snapshot.before != Impact(
        assignee_id=task.assignee_id,
        team_id=task.team_id,
        minutes=task.remaining_minutes,
    ):
        raise TicketCommandRejected(409, "STALE_APPROVAL_SNAPSHOT")
    expected = {reference.id: reference.version for reference in snapshot.workforce}
    people = {
        person for person in (task.assignee_id, snapshot.proposed.assignee_id) if person
    }
    if len(expected) != len(snapshot.workforce) or not people <= expected.keys():
        raise TicketCommandRejected(409, "INCOMPLETE_APPROVAL_SNAPSHOT")
    current = versions(expected)
    if current != expected:
        raise TicketCommandRejected(409, "STALE_APPROVAL_SNAPSHOT")
    return policy, task


def store_exception_snapshot(
    session: Session,
    snapshot: ExceptionSnapshot,
    expires_at: datetime,
    *,
    clock: Clock = utc_now,
) -> ExceptionProposal:
    """Stage server-sourced evidence for the caller's transaction."""
    now = read_utc(clock)
    if expires_at.utcoffset() is None or expires_at <= now:
        raise ValueError(
            "Exception proposal expiry must be timezone-aware and in the future."
        )
    policy, _ = lock_current_snapshot(session, snapshot, now)
    expires_at = min(expires_at, policy.expires_at, now + timedelta(hours=24))
    proposal = ExceptionProposal(
        id=uuid4(),
        ticket_id=snapshot.ticket.id,
        snapshot=snapshot.model_dump(mode="json"),
        created_at=now,
        expires_at=expires_at,
        version=1,
        decision_status="Pending",
        execution_status="Pending",
    )
    session.add(proposal)
    return proposal
