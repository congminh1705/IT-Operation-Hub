"""Authorize and record decisions without applying their business effects."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import Actor, SafeFacts, Target, write_audit
from app.modules.auth.models import Account
from app.modules.automation.policies import authority
from app.modules.automation.proposals import (
    ExceptionProposal,
    ExceptionSnapshot,
    Impact,
    PositiveVersion,
    VersionReference,
    lock_current_snapshot,
)
from app.modules.organization.models import Team
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.allocation import active_slots, validate_reservation


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedVersion: PositiveVersion
    decision: Literal["APPROVE", "REJECT"]
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)
    ]
    snapshot_versions: dict[UUID, PositiveVersion]

    @field_validator("reason")
    @classmethod
    def valid_reason(cls, value: str) -> str:
        if chr(0) in value:
            raise ValueError("Invalid decision reason.")
        return value


class ApprovalView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    version: int
    before: Impact
    after: Impact
    impact: str
    reason: str
    sources: tuple[VersionReference, ...]
    snapshot_versions: dict[UUID, int]
    decision_status: str
    execution_status: str
    before_assignee_name: str | None = None
    after_assignee_name: str | None = None
    before_team_name: str | None = None
    after_team_name: str | None = None


class ApprovalPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ApprovalView]
    page: int
    page_size: int
    total: int


def versions(snapshot: ExceptionSnapshot) -> dict[UUID, int]:
    return {
        item.id: item.version
        for item in (
            snapshot.ticket,
            snapshot.plan,
            snapshot.task,
            snapshot.policy,
            *snapshot.workforce,
        )
    }


def visible(db: Session, actor: Account, snapshot: ExceptionSnapshot) -> bool:
    ticket = db.get(Ticket, snapshot.ticket.id, populate_existing=True)
    return ticket is not None and authority(
        db,
        actor,
        sorted({ticket.team_id, snapshot.before.team_id, snapshot.proposed.team_id}),
    )


def view(
    db: Session, row: ExceptionProposal, snapshot: ExceptionSnapshot
) -> ApprovalView:
    before_person = (
        db.get(Account, snapshot.before.assignee_id)
        if snapshot.before.assignee_id
        else None
    )
    after_person = (
        db.get(Account, snapshot.proposed.assignee_id)
        if snapshot.proposed.assignee_id
        else None
    )
    before_team = db.get(Team, snapshot.before.team_id)
    after_team = db.get(Team, snapshot.proposed.team_id)
    return ApprovalView(
        id=row.id,
        version=row.version,
        before=snapshot.before,
        after=snapshot.proposed,
        impact=snapshot.impact_summary,
        reason=snapshot.reason,
        sources=snapshot.sources,
        snapshot_versions=versions(snapshot),
        decision_status=row.decision_status,
        execution_status=row.execution_status,
        before_assignee_name=before_person.display_name if before_person else None,
        after_assignee_name=after_person.display_name if after_person else None,
        before_team_name=before_team.name if before_team else None,
        after_team_name=after_team.name if after_team else None,
    )


def scoped(
    db: Session, actor: Account, proposal_id: UUID, *, lock: bool = False
) -> tuple[ExceptionProposal, ExceptionSnapshot]:
    if not actor.active or actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    row = db.get(
        ExceptionProposal, proposal_id, with_for_update=lock, populate_existing=True
    )
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    snapshot = ExceptionSnapshot.model_validate(row.snapshot)
    if not visible(db, actor, snapshot):
        raise TicketCommandRejected(404, "NOT_FOUND")
    return row, snapshot


def get_approval(db: Session, actor: Account, proposal_id: UUID) -> ApprovalView:
    return view(db, *scoped(db, actor, proposal_id))


def list_approvals(
    db: Session,
    actor: Account,
    page: int,
    page_size: int,
    *,
    pending_only: bool = False,
) -> ApprovalPage:
    if not actor.active or actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    items = []
    for row in db.scalars(
        select(ExceptionProposal).order_by(
            ExceptionProposal.created_at.desc(), ExceptionProposal.id
        )
    ):
        snapshot = ExceptionSnapshot.model_validate(row.snapshot)
        if visible(db, actor, snapshot):
            item = view(db, row, snapshot)
            if not pending_only or item.decision_status == "Pending":
                items.append(item)
    offset = (page - 1) * page_size
    return ApprovalPage(
        items=items[offset : offset + page_size],
        total=len(items),
        page=page,
        page_size=page_size,
    )


def decide(
    db: Session, actor: Account, proposal_id: UUID, body: ApprovalDecision, clock: Clock
) -> CommandResult:
    row, snapshot = scoped(db, actor, proposal_id, lock=True)
    if row.decision_status != "Pending" or row.version != body.expectedVersion:
        raise TicketCommandRejected(409, "STALE_APPROVAL_VERSION")
    if body.snapshot_versions != versions(snapshot):
        raise TicketCommandRejected(409, "STALE_APPROVAL_SNAPSHOT")
    now = read_utc(clock)
    decision_status = "Approved" if body.decision == "APPROVE" else "Rejected"
    if row.expires_at <= now:
        decision_status = "Expired"
    else:
        try:
            _, task = lock_current_snapshot(db, snapshot, now)
            if body.decision == "APPROVE":
                proposed = snapshot.proposed
                if (
                    proposed.assignee_id is None
                    or proposed.minutes != task.remaining_minutes
                ):
                    raise TicketCommandRejected(409, "APPROVAL_INFEASIBLE")
                validate_reservation(
                    db,
                    task,
                    proposed.assignee_id,
                    list(snapshot.proposed_slots),
                    task.remaining_minutes,
                    now,
                    active_slots(db, task),
                    expected_workforce_version=versions(snapshot)[proposed.assignee_id],
                    proposed_team_id=proposed.team_id,
                )
        except TicketCommandRejected:
            decision_status = "Superseded"

    row.decision_status = decision_status
    row.version += 1
    row.decided_by = actor.id
    row.decided_at = now
    row.decision_reason = (
        body.reason if decision_status in {"Approved", "Rejected"} else None
    )
    write_audit(
        db,
        actor=Actor("user", actor.id),
        action=f"approval.{decision_status.lower()}",
        target=Target("exception_proposal", row.id),
        before=SafeFacts(version=body.expectedVersion),
        after=SafeFacts(version=row.version),
        clock=lambda: now,
    )
    return CommandResult(row.id, row.version)
