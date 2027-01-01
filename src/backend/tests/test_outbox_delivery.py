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
        "fixture_projection",
        MetaData(),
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
            id=event.aggregate_id,
            version=event.aggregate_version,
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
        events = {
            e.id: e.aggregate_version for e in session.scalars(select(DomainEvent))
        }
        versions = {
            r.id: events[r.event_id] for r in session.scalars(select(OutboxDelivery))
        }
    newer, older = sorted(
        retried, key=lambda claim: versions[claim.delivery_id], reverse=True
    )
    with pytest.raises(RuntimeError, match="worker stopped"):
        consume(database, newer.delivery_id, newer.attempt, {PURPOSE: crash}, retry_now)
    with database.session() as session:
        assert (
            session.execute(select(projection.c.version)).scalar_one_or_none() is None
        )
    assert consume(database, newer.delivery_id, 1, {PURPOSE: handle}, retry_now) is None
    assert consume(database, newer.delivery_id, 2, {PURPOSE: handle}, retry_now) == {
        "version": 2
    }
    assert consume(database, newer.delivery_id, 2, {PURPOSE: crash}, retry_now) == {
        "version": 2
    }
    assert consume(database, older.delivery_id, 2, {PURPOSE: handle}, retry_now) == {
        "version": None
    }
    with database.session() as session:
        assert session.execute(select(projection.c.version)).scalar_one() == 2


def test_broker_outage_recovery_and_dead_letter(database: Database) -> None:
    from kombu.exceptions import OperationalError

    from app.workers.delivery import MAX_ATTEMPTS, delivery_metrics

    enqueue(database, uuid4(), 1)

    def offline(queue: str, claim: Claim) -> None:
        raise OperationalError("broker unavailable")

    routes = {PURPOSE: "index"}
    publish_due(database, routes, offline, NOW, broker_errors=(OperationalError,))
    assert claim_due(database, (PURPOSE,), NOW) == []
    assert delivery_metrics(database, NOW + timedelta(seconds=5)) == {
        "pending": 1,
        "dead": 0,
        "oldest_pending_seconds": 5,
    }
    # A core DB transaction succeeds while the broker is down.
    enqueue(database, uuid4(), 2)
    recovered = NOW + timedelta(seconds=10)

    def online(queue: str, claim: Claim) -> None:
        result = consume(
            database,
            claim.delivery_id,
            claim.attempt,
            {PURPOSE: lambda session, event: {"version": event.aggregate_version}},
            recovered,
        )
        assert result is not None

    publish_due(database, routes, online, recovered)
    assert delivery_metrics(database, recovered)["pending"] == 0

    enqueue(database, uuid4(), 3)
    for attempt in range(MAX_ATTEMPTS):
        when = NOW + timedelta(minutes=10 * attempt)
        publish_due(database, routes, offline, when, broker_errors=(OperationalError,))
    assert claim_due(database, (PURPOSE,), NOW + timedelta(days=1)) == []
    assert delivery_metrics(database, NOW + timedelta(days=1))["dead"] == 1
    with database.session() as session:
        dead = session.scalars(
            select(OutboxDelivery).where(OutboxDelivery.dead_at.is_not(None))
        ).one()
        assert dead.attempt == MAX_ATTEMPTS
        assert dead.failure_code == "broker_unavailable"


def test_celery_recovers_after_broker_unavailable(database: Database) -> None:
    import os
    import time
    from datetime import UTC, datetime

    from celery import Celery
    from celery.contrib.testing.worker import start_worker

    from app.workers.runtime import app as runtime
    from app.workers.transport import Consumer, bind_delivery

    redis_url = os.getenv("ITOH_TEST_REDIS_URL")
    if redis_url is None:
        pytest.skip("Set ITOH_TEST_REDIS_URL to isolated Redis.")

    prefix = f"wf05-{uuid4()}:"

    def make_worker(broker: str) -> Celery:
        worker = Celery("outbox-test", broker=broker)
        worker.conf.update(
            task_queues=runtime.conf.task_queues,
            task_default_queue="sla",
            task_create_missing_queues=False,
            task_ignore_result=True,
            broker_transport_options={
                "max_retries": 0,
                "socket_connect_timeout": 1,
                "global_keyprefix": prefix,
            },
        )
        bind_delivery(
            worker,
            lambda: database,
            {
                PURPOSE: Consumer(
                    "index", lambda session, event: {"version": event.aggregate_version}
                )
            },
        )
        return worker

    enqueue(database, uuid4(), 4)
    with make_worker("redis://127.0.0.1:1/0") as unavailable:
        unavailable.tasks["itoh.outbox.dispatch"]()
    with database.transaction() as session:
        row = session.scalars(select(OutboxDelivery)).one()
        assert row.failure_code == "broker_unavailable"
        assert row.delivered_at is None
        row.available_at = datetime.now(UTC) - timedelta(seconds=1)
    with (
        make_worker(redis_url) as recovered,
        start_worker(recovered, perform_ping_check=False, queues=["index"]),
    ):
        recovered.tasks["itoh.outbox.dispatch"]()
        for _ in range(50):
            with database.session() as session:
                row = session.scalars(select(OutboxDelivery)).one()
                if row.delivered_at is not None:
                    assert row.effect == {"version": 4}
                    assert row.attempt == 2
                    return
            time.sleep(0.1)
    pytest.fail("The index worker did not consume the recovered delivery.")


def test_health_distinguishes_broker_and_core_database(
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json

    from fastapi import Response

    from app.health import ready
    from app.workers.health import main

    dsn = database.engine.url.set(drivername="postgresql").render_as_string(
        hide_password=False
    )
    monkeypatch.setenv("ITOH_DATABASE_DSN", dsn)
    monkeypatch.setenv("ITOH_REDIS_URL", "redis://127.0.0.1:1/0")
    enqueue(database, uuid4(), 1)
    assert main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["database_ready"] is True
    assert report["broker_ready"] is False
    assert report["pending"] == 1
    assert ready(Response()).status == "ok"


def test_expired_attempt_cannot_reschedule_or_overwrite_recovery(
    database: Database,
) -> None:
    from app.workers.delivery import Handler, record_failure

    enqueue(database, uuid4(), 1)
    (first,) = claim_due(database, (PURPOSE,), NOW)
    expired = NOW + timedelta(minutes=2)
    record_failure(database, first.delivery_id, 1, expired, "broker_unavailable")
    (retry,) = claim_due(database, (PURPOSE,), expired)
    assert retry.attempt == 2
    record_failure(database, retry.delivery_id, 2, expired, "broker_unavailable")
    later = expired + timedelta(minutes=1)
    (recovered,) = claim_due(database, (PURPOSE,), later)
    record_failure(database, first.delivery_id, 1, later, "broker_unavailable")
    handlers: dict[str, Handler] = {PURPOSE: lambda db, event: {"ok": True}}
    assert consume(database, recovered.delivery_id, 3, handlers, later) == {"ok": True}
    with database.session() as db:
        row = db.get_one(OutboxDelivery, recovered.delivery_id)
        assert row.failure_code is None and row.delivered_at == later
