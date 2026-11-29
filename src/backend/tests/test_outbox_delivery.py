from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, Uuid, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.infrastructure.database import Database
from app.infrastructure.events import Actor, Target, enqueue_event
from app.infrastructure.models import DomainEvent, OutboxDelivery
from app.workers.delivery import Claim, Effect, claim_due, consume, publish_due

NOW = datetime(2026, 11, 29, tzinfo=UTC)
PURPOSE = "fixture.project"


def enqueue(database: Database, aggregate_id: UUID, version: int) -> None:
    with database.transaction() as session:
        enqueue_event(
            session,
            actor=Actor("user", uuid4()),
            target=Target("fixture", aggregate_id),
            event_type="fixture.updated",
            schema_version=1,
            aggregate_version=version,
            correlation_id=uuid4(),
            handlers=(PURPOSE,),
            clock=lambda: NOW,
        )


def test_leased_delivery_replays_committed_effect_and_preserves_newer_version(
    database: Database,
) -> None:
    projection = Table(
        "fixture_projection", MetaData(),
        Column("id", Uuid, primary_key=True),
        Column("version", Integer, nullable=False),
    )
    projection.create(database.engine)
    aggregate_id = uuid4()
    enqueue(database, aggregate_id, 1)
    enqueue(database, aggregate_id, 2)
    published: list[Claim] = []

    def publish(queue: str, claim: Claim) -> None:
        assert queue == "index"
        published.append(claim)

    publish_due(database, {PURPOSE: "index"}, publish, NOW)
    assert len(published) == 2
    assert claim_due(database, (PURPOSE,), NOW) == []
    retry_now = NOW + timedelta(minutes=3)
    retried = claim_due(database, (PURPOSE,), retry_now)
    assert {claim.attempt for claim in retried} == {2}
    assert consume(database, published[0].delivery_id, 1, {}, retry_now) is None

    def handle(session: Session, event: DomainEvent) -> Effect:
        query = pg_insert(projection).values(
            id=event.aggregate_id, version=event.aggregate_version,
        )
        result = session.execute(
            query.on_conflict_do_update(
                index_elements=[projection.c.id],
                set_={"version": query.excluded.version},
                where=projection.c.version < query.excluded.version,
            ).returning(projection.c.version)
        ).scalar_one_or_none()
        return {"version": result}

    def crash(session: Session, event: DomainEvent) -> Effect:
        handle(session, event)
        raise RuntimeError("worker stopped before commit")

    with database.session() as session:
        events = {e.id: e.aggregate_version for e in session.scalars(select(DomainEvent))}
        versions = {r.id: events[r.event_id] for r in session.scalars(select(OutboxDelivery))}
    newer, older = sorted(retried, key=lambda claim: versions[claim.delivery_id], reverse=True)
    with pytest.raises(RuntimeError, match="worker stopped"):
        consume(database, newer.delivery_id, newer.attempt, {PURPOSE: crash}, retry_now)
    with database.session() as session:
        assert session.execute(select(projection.c.version)).scalar_one_or_none() is None
    assert consume(database, newer.delivery_id, 1, {PURPOSE: handle}, retry_now) is None
    assert consume(database, newer.delivery_id, 2, {PURPOSE: handle}, retry_now) == {"version": 2}
    assert consume(database, newer.delivery_id, 2, {PURPOSE: crash}, retry_now) == {"version": 2}
    assert consume(database, older.delivery_id, 2, {PURPOSE: handle}, retry_now) == {"version": None}
    with database.session() as session:
        assert session.execute(select(projection.c.version)).scalar_one() == 2
