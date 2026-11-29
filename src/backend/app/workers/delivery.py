"""Transactional delivery of committed outbox intents."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.infrastructure.database import Database
from app.infrastructure.models import DomainEvent, OutboxDelivery, Scalar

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
) -> list[Claim]:
    if limit < 1 or lease <= timedelta(0):
        raise ValueError("Claim limit and lease must be positive.")
    with database.transaction() as session:
        rows = session.scalars(
            select(OutboxDelivery)
            .where(
                OutboxDelivery.handler_purpose.in_(purposes),
                OutboxDelivery.delivered_at.is_(None),
                OutboxDelivery.available_at <= now,
                or_(OutboxDelivery.lease_until.is_(None), OutboxDelivery.lease_until <= now),
            )
            .order_by(OutboxDelivery.available_at, OutboxDelivery.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        claims = []
        for row in rows:
            row.attempt += 1
            row.lease_until = now + lease
            claims.append(Claim(row.id, row.attempt, row.handler_purpose))
        return claims


def publish_due(
    database: Database,
    routes: Mapping[str, str],
    publish: Callable[[str, Claim], None],
    now: datetime,
) -> None:
    for claim in claim_due(database, tuple(routes), now):
        publish(routes[claim.purpose], claim)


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
        if row.attempt != attempt or row.lease_until is None or row.lease_until <= now:
            return None
        event = session.get_one(DomainEvent, row.event_id)
        effect = handler(session, event)
        row.effect = effect
        row.delivered_at = now
        row.lease_until = None
        return effect
