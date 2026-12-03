"""Route worker traffic without granting access to business commands."""

import os

from celery import Celery  # type: ignore[import-untyped]
from kombu.entity import Exchange, Queue

QUEUES = ("ai", "sla", "index")

app = Celery(
    "itoh", broker=os.environ.get("ITOH_REDIS_URL", "redis://127.0.0.1:6379/0")
)
app.conf.update(
    task_queues=tuple(Queue(name, Exchange(name), routing_key=name) for name in QUEUES),  # type: ignore[no-untyped-call]
    task_default_queue="sla",
    task_create_missing_queues=False,
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_routes={
        "itoh.ai.*": {"queue": "ai"},
        "itoh.sla.*": {"queue": "sla"},
        "itoh.index.*": {"queue": "index"},
    },
)


database_dsn = os.environ.get("ITOH_DATABASE_DSN")
if database_dsn:
    from app.infrastructure.clock import utc_now
    from app.infrastructure.database import Database, create_database_engine
    from app.modules.automation.intake import evaluate_ticket_event
    from app.modules.automation.re_evaluation import PURPOSE, affected_work_handler
    from app.modules.notifications.service import PURPOSES, consume_notification
    from app.workers.sla import bind_sla_scan
    from app.workers.transport import Consumer, bind_delivery

    database = Database(create_database_engine(database_dsn))
    consumer = Consumer("sla", affected_work_handler(database, utc_now))
    bind_delivery(
        app,
        lambda: database,
        {
            purpose: consumer
            for purpose in (
                PURPOSE,
                "workforce.affected_work",
                "work_management.affected_work",
            )
        }
        | {purpose: Consumer("sla", consume_notification) for purpose in PURPOSES}
        | {
            "ticket.intake_evaluation": Consumer(
                "ai", lambda db, event: evaluate_ticket_event(db, event, utc_now)
            )
        },
    )

    bind_sla_scan(app, database, utc_now)

    attachment_root = os.environ.get("ITOH_PRIVATE_ATTACHMENT_ROOT")
    if attachment_root:
        from pathlib import Path

        from app.modules.attachments.service import reconcile
        from app.modules.attachments.storage import LocalStorage

        attachment_store = LocalStorage(Path(attachment_root))

        def reconcile_attachments() -> None:
            reconcile(database, attachment_store, utc_now())

        app.task(name="itoh.sla.reconcile_attachments")(reconcile_attachments)
        app.conf.beat_schedule["attachment-orphan-reconciliation"] = {
            "task": "itoh.sla.reconcile_attachments",
            "schedule": 300.0,
        }
