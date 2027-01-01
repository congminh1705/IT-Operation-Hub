"""Transactional delivery of committed outbox intents."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from random import uniform
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.infrastructure.database import Database
from app.infrastructure.models import DomainEvent, OutboxDelivery, Scalar
from app.infrastructure.observability import emit

MAX_ATTEMPTS = 5

type Effect = dict[str, Scalar]
type Handler = Callable[[Session, DomainEvent], Effect]


@dataclass(frozen=True)
class Claim:
    delivery_id: UUID
    attempt: int
    purpose: str


def claim_due(
    database: Database,
    purposes: tuple[str, ...],
    now: datetime,
    *,
    limit: int = 25,
    lease: timedelta = timedelta(minutes=2),
    aggregate_ids: frozenset[UUID] | None = None,
) -> list[Claim]:
    if limit < 1 or lease <= timedelta(0):
        raise ValueError("Claim limit and lease must be positive.")
    with database.transaction() as session:
        query = select(OutboxDelivery)
        if aggregate_ids is not None:
            query = query.where(
                OutboxDelivery.event_id.in_(
                    select(DomainEvent.id).where(
                        DomainEvent.aggregate_id.in_(aggregate_ids)
                    )
                )
            )
        rows = session.scalars(
            query.where(
                OutboxDelivery.handler_purpose.in_(purposes),
                OutboxDelivery.delivered_at.is_(None),
                OutboxDelivery.dead_at.is_(None),
                OutboxDelivery.available_at <= now,
                or_(
                    OutboxDelivery.lease_until.is_(None),
                    OutboxDelivery.lease_until <= now,
                ),
            )
            .order_by(OutboxDelivery.available_at, OutboxDelivery.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        claims = []
        for row in rows:
            if row.attempt >= MAX_ATTEMPTS * (1 + row.redrive_count):
                dead_letter(row, now, "lease_expired")
                continue
            row.attempt += 1
            row.lease_until = now + lease
            claims.append(Claim(row.id, row.attempt, row.handler_purpose))
        return claims


def publish_due(
    database: Database,
    routes: Mapping[str, str],
    publish: Callable[[str, Claim], None],
    now: datetime,
    *,
    broker_errors: tuple[type[Exception], ...] = (),
) -> None:
    for claim in claim_due(database, tuple(routes), now):
        try:
            publish(routes[claim.purpose], claim)
        except broker_errors:
            record_failure(
                database, claim.delivery_id, claim.attempt, now, "broker_unavailable"
            )


def consume(
    database: Database,
    delivery_id: UUID,
    attempt: int,
    handlers: Mapping[str, Handler],
    now: datetime,
) -> Effect | None:
    """Return the committed result on replay, including after broker ack loss.

    Handlers stage database writes in the supplied transaction. They must use
    source versions when applying projections and stage external work as intents.
    """
    with database.transaction() as session:
        row = session.get(OutboxDelivery, delivery_id, with_for_update=True)
        if row is None:
            return None
        handler = handlers.get(row.handler_purpose)
        if handler is None:
            return None
        if row.delivered_at is not None:
            return row.effect
        if (
            row.dead_at is not None
            or row.attempt != attempt
            or row.lease_until is None
            or row.lease_until <= now
        ):
            return None
        event = session.get_one(DomainEvent, row.event_id)
        emit(
            "outbox_attempt",
            event_id=str(event.id),
            correlation_id=str(event.correlation_id),
            delivery_id=str(delivery_id),
            attempt=attempt,
        )
        effect = handler(session, event)
        row.effect = effect
        row.failure_code = None
        row.delivered_at = now
        row.lease_until = None
        return effect


def dead_letter(row: OutboxDelivery, now: datetime, code: str) -> None:
    row.dead_at = now
    row.failure_code = code
    row.lease_until = None


def record_failure(
    database: Database,
    delivery_id: UUID,
    attempt: int,
    now: datetime,
    code: str,
) -> None:
    with database.transaction() as session:
        row = session.get(OutboxDelivery, delivery_id, with_for_update=True)
        if (
            row is None
            or row.delivered_at is not None
            or row.dead_at is not None
            or row.attempt != attempt
            or row.lease_until is None
            or row.lease_until <= now
        ):
            return
        if row.attempt >= MAX_ATTEMPTS * (1 + row.redrive_count):
            dead_letter(row, now, code)
            return
        row.failure_code = code
        row.lease_until = None
        delay = min(
            240, 8 * 2 ** (max(0, row.attempt - row.redrive_count * MAX_ATTEMPTS - 1))
        )
        row.available_at = now + timedelta(seconds=delay * uniform(1, 1.25))


def delivery_metrics(database: Database, now: datetime) -> dict[str, int]:
    with database.session() as session:
        pending = OutboxDelivery.dead_at.is_(None)
        pending_count, oldest, dead_count = session.execute(
            select(
                func.count().filter(pending),
                func.min(DomainEvent.occurred_at).filter(pending),
                func.count().filter(OutboxDelivery.dead_at.is_not(None)),
            )
            .select_from(OutboxDelivery)
            .join(DomainEvent)
            .where(OutboxDelivery.delivered_at.is_(None))
        ).one()
    return {
        "pending": pending_count,
        "dead": dead_count,
        "oldest_pending_seconds": max(0, int((now - oldest).total_seconds()))
        if oldest
        else 0,
    }
