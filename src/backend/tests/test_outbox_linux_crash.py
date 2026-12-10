"""Opt-in Linux process test for Redis redelivery after PostgreSQL commit."""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from celery import Celery
from redis import Redis
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.infrastructure.database import Database, create_database_engine
from app.infrastructure.events import Actor, Target, enqueue_event
from app.infrastructure.models import DomainEvent, OutboxDelivery
from app.workers import transport
from app.workers.delivery import Effect, Handler
from app.workers.runtime import app as runtime

PURPOSE = "fixture.crash_after_commit"


def bind(database: Database, redis_url: str, prefix: str) -> Celery:
    app = Celery("wf05-crash", broker=redis_url)
    app.conf.update(
        task_queues=runtime.conf.task_queues,
        task_default_queue=runtime.conf.task_default_queue,
        task_create_missing_queues=False,
        task_ignore_result=True,
        broker_transport_options={"global_keyprefix": prefix, "visibility_timeout": 2},
    )

    def handle(session: Session, event: DomainEvent) -> Effect:
        count = session.execute(
            text("UPDATE fixture_effect SET count = count + 1 RETURNING count")
        ).scalar_one()
        return {"count": count}

    transport.bind_delivery(
        app, lambda: database, {PURPOSE: transport.Consumer("index", handle)}
    )
    return app


def worker_main() -> None:
    database = Database(create_database_engine(os.environ["WF05_SCHEMA_DSN"]))
    app = bind(
        database, os.environ["ITOH_TEST_REDIS_URL"], os.environ["WF05_REDIS_PREFIX"]
    )
    marker = Path(os.environ["WF05_WORKER_MARKER"])
    from app.workers.delivery import consume


    def observe(
        database: Database,
        delivery_id: UUID,
        attempt: int,
        handlers: Mapping[str, Handler],
        now: datetime,
    ) -> Effect | None:
        result = consume(database, delivery_id, attempt, handlers, now)
        marker.write_text(str(result))
        if os.environ["WF05_PAUSE_BEFORE_ACK"] == "1":
            time.sleep(120)
        return result

    with patch.object(transport, "consume", observe):
        app.worker_main(["worker", "--pool=solo", "-Q", "index", "--loglevel=INFO"])


def wait_for(predicate: Callable[[], bool], timeout: float = 45) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.1)
    pytest.fail("Timed out waiting for Linux worker or Redis ACK")


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux worker SIGKILL")
def test_worker_sigkill_after_commit_before_ack(
    database: Database, tmp_path: Path
) -> None:
    redis_url = os.getenv("ITOH_TEST_REDIS_URL")
    if not redis_url:
        pytest.skip("Set ITOH_TEST_REDIS_URL to disposable Redis")
    prefix = f"wf05-sigkill-{uuid4()}:"
    app = bind(database, redis_url, prefix)
    with database.transaction() as session:
        session.execute(text("CREATE TABLE fixture_effect (count integer NOT NULL)"))
        session.execute(text("INSERT INTO fixture_effect VALUES (0)"))
        enqueue_event(
            session,
            actor=Actor("user", uuid4()),
            target=Target("fixture", uuid4()),
            event_type="fixture.changed",
            schema_version=1,
            aggregate_version=1,
            correlation_id=uuid4(),
            handlers=(PURPOSE,),
            clock=lambda: datetime.now(UTC),
        )
    dsn = database.engine.url.render_as_string(hide_password=False)
    broker = Redis.from_url(redis_url)

    def start_worker(marker: Path, pause: bool) -> subprocess.Popen[bytes]:
        env = dict(
            os.environ,
            WF05_SCHEMA_DSN=dsn,
            WF05_REDIS_PREFIX=prefix,
            WF05_WORKER_MARKER=str(marker),
            WF05_PAUSE_BEFORE_ACK=str(int(pause)),
        )
        return subprocess.Popen([sys.executable, __file__], env=env)

    first_marker = tmp_path / "first"
    retry_marker = tmp_path / "retry"
    first = start_worker(first_marker, pause=True)
    second = None
    try:
        app.tasks["itoh.outbox.dispatch"]()
        wait_for(first_marker.exists)
        with database.session() as session:
            row = session.scalars(select(OutboxDelivery)).one()
            assert row.delivered_at is not None
            assert row.effect == {"count": 1}
        assert broker.hlen(prefix + "unacked") == 1
        first.kill()
        assert first.wait(timeout=10) == -9
        assert broker.hlen(prefix + "unacked") == 1
        time.sleep(2.1)
        second = start_worker(retry_marker, pause=False)
        wait_for(retry_marker.exists)
        wait_for(lambda: broker.hlen(prefix + "unacked") == 0)
        assert retry_marker.read_text() == "{'count': 1}"
        with database.session() as session:
            assert (
                session.execute(text("SELECT count FROM fixture_effect")).scalar_one()
                == 1
            )
            assert session.scalars(select(OutboxDelivery)).one().attempt == 1
        print("SIGKILL=-9; Redis unacked 1 -> 0; durable effect count=1, attempt=1")
    finally:
        for worker in (first, second):
            if worker is not None and worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait(timeout=10)
        broker.close()
        app.close()


if __name__ == "__main__":
    worker_main()
