"""Isolated INT-03 browser evidence using the production Celery consumer registry."""

import json
import os
import sys
import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

from celery import Celery
from celery.contrib.testing.worker import start_worker
from real_auth_browser import database
from sqlalchemy import func, select

from app.infrastructure.clock import utc_now
from app.infrastructure.events import Actor, Target, enqueue_event
from app.infrastructure.models import OutboxDelivery
from app.modules.auth.models import Account
from app.modules.tickets.models import Ticket
from app.workers.registry import delivery_consumers
from app.workers.transport import bind_delivery


def application() -> Celery:
    from kombu import Exchange, Queue

    assert os.environ["ITOH_REAL_E2E_SCHEMA"].startswith("int01_")
    application = Celery("int03-browser", broker=os.environ["ITOH_TEST_REDIS_URL"])
    application.conf.update(
        task_queues=tuple(
            Queue(name, Exchange(name), routing_key=name)
            for name in ("ai", "sla", "index")
        ),
        task_default_queue="sla",
        task_create_missing_queues=False,
        task_ignore_result=True,
        broker_transport_options={
            "global_keyprefix": os.environ["ITOH_REAL_E2E_SCHEMA"] + ":"
        },
    )
    return application


def run() -> None:
    db = database()
    consumers = delivery_consumers(db, utc_now)
    worker = application()
    bind_delivery(worker, lambda: db, consumers)
    with start_worker(
        worker, perform_ping_check=False, queues=["sla", "ai"], pool="solo"
    ):
        ready = False
        while True:
            worker.tasks["itoh.outbox.dispatch"]()
            if not ready:
                with db.session() as session:
                    pending = session.scalar(
                        select(func.count())
                        .select_from(OutboxDelivery)
                        .where(
                            OutboxDelivery.handler_purpose.in_(tuple(consumers)),
                            OutboxDelivery.delivered_at.is_(None),
                            OutboxDelivery.dead_at.is_(None),
                        )
                    )
                if pending == 0:
                    print("INT03_WORKER_READY", flush=True)
                    ready = True
            time.sleep(0.1)


def replay(delivery_id: UUID) -> None:
    db = database()
    with db.session() as session:
        row = session.get_one(OutboxDelivery, delivery_id)
        assert row.delivered_at is not None and row.effect is not None
        attempt = row.attempt
    worker = application()
    worker.send_task(
        "itoh.outbox.consume",
        args=[str(delivery_id), attempt],
        queue="sla",
        retry=False,
    )
    worker.close()


def risk(ticket_id: UUID) -> None:
    db = database()
    now = datetime.now(UTC)
    with db.transaction() as session:
        ticket = session.get_one(Ticket, ticket_id)
        actor = session.scalars(
            select(Account).where(Account.email == "admin@integration.invalid")
        ).one()
        ids = [
            enqueue_event(
                session,
                actor=Actor("user", actor.id),
                target=Target("ticket", ticket.id),
                event_type="ticket.sla_risk",
                schema_version=1,
                aggregate_version=ticket.version,
                correlation_id=uuid4(),
                handlers=("automation.affected_work",),
                clock=lambda: now,
            )
            for _ in range(2)
        ]
    print(json.dumps([str(id) for id in ids]))


def initial_assignment(task_id: UUID, policy_id: UUID, candidate_id: UUID) -> None:
    from app.modules.automation.execution import execute_assignment, prepare_assignment
    from app.modules.automation.policies import AutomationPolicy

    db = database()
    with db.session() as session:
        actor_id = session.get_one(AutomationPolicy, policy_id).grantor_id
    snapshot = prepare_assignment(
        db,
        actor_id=actor_id,
        task_id=task_id,
        policy_id=policy_id,
        candidate_id=candidate_id,
        work_kind="general",
        clock=utc_now,
    )
    result = execute_assignment(db, uuid4(), snapshot, utc_now)
    print(json.dumps({"id": str(result.id), "version": result.version}))


if __name__ == "__main__":
    assert os.environ["ITOH_REAL_E2E_SCHEMA"].startswith("int01_")
    if sys.argv[1:] == ["run"]:
        run()
    elif sys.argv[1:2] == ["replay"]:
        replay(UUID(sys.argv[2]))
    elif sys.argv[1:2] == ["risk"]:
        risk(UUID(sys.argv[2]))
    elif sys.argv[1:2] == ["initial"]:
        initial_assignment(UUID(sys.argv[2]), UUID(sys.argv[3]), UUID(sys.argv[4]))
    else:
        raise SystemExit("Unknown INT-03 evidence command")
