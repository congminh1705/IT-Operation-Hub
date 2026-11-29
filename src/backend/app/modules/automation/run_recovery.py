"""Authorized recovery of failed automation runs without replaying completed effects."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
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
from app.infrastructure.models import DomainEvent, OutboxDelivery
from app.modules.auth.models import Account
from app.modules.automation.affected_work import (
    RE_EVALUATION_EVENT,
    current_source_version,
)
from app.modules.automation.runs import RUN_PURPOSES, event_scope, run_version
from app.modules.tickets.assignment import TicketCommandRejected

RETRYABLE = {"broker_unavailable", "lease_expired", "consumer_transient"}


class RunRecovery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedVersion: int = Field(ge=1, strict=True)
    mode: Literal["RETRY", "RE_EVALUATE"] = "RETRY"


class RunAccepted(BaseModel):
    run_id: UUID
    status: Literal["Queued"] = "Queued"
    request_id: str


def recover_run(
    db: Session, actor: Account, run_id: UUID, body: RunRecovery, clock: Clock
) -> CommandResult:
    statement = (
        select(OutboxDelivery, DomainEvent)
        .join(DomainEvent)
        .where(
            OutboxDelivery.id == run_id,
            OutboxDelivery.handler_purpose.in_(RUN_PURPOSES),
            event_scope(db, actor),
        )
    )
    scoped = db.execute(statement).one_or_none()
    if scoped is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    result = db.execute(
        statement.with_for_update(
            of=OutboxDelivery, skip_locked=True
        ).execution_options(populate_existing=True)
    ).one_or_none()
    if result is None:
        raise TicketCommandRejected(409, "RUN_BUSY")
    row, event = result
    if body.expectedVersion != run_version(row):
        raise TicketCommandRejected(409, "STALE_RUN_VERSION")
    if row.delivered_at is not None or row.dead_at is None or row.effect is not None:
        raise TicketCommandRejected(409, "RUN_RECOVERY_UNAVAILABLE")
    current = current_source_version(db, event)
    if current is None or event.schema_version != 1:
        raise TicketCommandRejected(409, "RUN_SOURCE_UNAVAILABLE")
    now = read_utc(clock)
    if body.mode == "RETRY":
        if current != event.aggregate_version:
            raise TicketCommandRejected(409, "RUN_RE_EVALUATION_REQUIRED")
        if row.failure_code not in RETRYABLE or row.redrive_count != 0:
            raise TicketCommandRejected(409, "RUN_RETRY_UNAVAILABLE")
        row.redrive_count += 1
        row.dead_at = None
        row.lease_until = None
        row.failure_code = None
        row.available_at = now
        queued = row
        action = "automation.run_retry_requested"
    else:
        if current == event.aggregate_version:
            raise TicketCommandRejected(409, "RUN_SOURCE_UNCHANGED")
        existing = db.scalar(
            select(OutboxDelivery)
            .join(DomainEvent)
            .where(
                DomainEvent.causation_id == event.id,
                DomainEvent.event_type == RE_EVALUATION_EVENT,
                DomainEvent.aggregate_version == current,
                OutboxDelivery.handler_purpose == "automation.affected_work",
            )
        )
        if existing is not None:
            if existing.delivered_at is not None or existing.dead_at is not None:
                raise TicketCommandRejected(409, "RUN_RE_EVALUATION_ALREADY_PROCESSED")
            return CommandResult(existing.id, run_version(existing))
        event_id = enqueue_event(
            db,
            actor=Actor("user", actor.id),
            target=Target(event.aggregate_type, event.aggregate_id),
            event_type=RE_EVALUATION_EVENT,
            schema_version=1,
            aggregate_version=current,
            correlation_id=event.correlation_id,
            causation_id=event.id,
            handlers=("automation.affected_work",),
            facts=SafeFacts(version=current),
            clock=lambda: now,
        )
        db.flush()
        queued = db.scalars(
            select(OutboxDelivery).where(OutboxDelivery.event_id == event_id)
        ).one()
        action = "automation.run_re_evaluation_requested"

    write_audit(
        db,
        actor=Actor("user", actor.id),
        action=action,
        target=Target("automation_run", run_id),
        before=SafeFacts(version=body.expectedVersion),
        after=SafeFacts(version=run_version(queued)),
        clock=lambda: now,
    )
    return CommandResult(queued.id, run_version(queued))
