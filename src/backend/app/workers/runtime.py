"""Route worker traffic without granting access to business commands."""

import os

from celery import Celery
from celery.signals import after_setup_logger
from kombu.entity import Exchange, Queue

from app.infrastructure.observability import logger as telemetry_logger


@after_setup_logger.connect
def enable_worker_telemetry(**kwargs: object) -> None:
    """Keep operational events visible even with Celery's WARNING default."""
    telemetry_logger.setLevel("INFO")


QUEUES = ("ai", "sla", "index")

app = Celery(
    "itoh", broker=os.environ.get("ITOH_REDIS_URL", "redis://127.0.0.1:6379/0")
)
app.conf.update(
    task_queues=tuple(Queue(name, Exchange(name), routing_key=name) for name in QUEUES),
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
    from app.workers.registry import delivery_consumers
    from app.workers.sla import bind_sla_scan
    from app.workers.transport import bind_delivery

    database = Database(create_database_engine(database_dsn))
    bind_delivery(app, lambda: database, delivery_consumers(database, utc_now))

    bind_sla_scan(app, database, utc_now)

    from app.modules.assistant.storage import purge
    from app.modules.assistant.task_actions import purge_expired_task_actions
    from app.modules.assistant.ticket_actions import purge_expired_actions
    from app.modules.assistant.ticket_drafts import purge_expired_drafts

    def purge_assistant_history() -> None:
        with database.transaction() as db:
            now = utc_now()
            purge_expired_drafts(db, now)
            purge_expired_actions(db, now)
            purge_expired_task_actions(db, now)
            purge(db, now)

    app.task(name="itoh.sla.purge_assistant_history")(purge_assistant_history)
    app.conf.beat_schedule["assistant-history-retention"] = {
        "task": "itoh.sla.purge_assistant_history",
        "schedule": 3600.0,
    }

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
