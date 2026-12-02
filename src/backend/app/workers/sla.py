from celery import Celery  # type: ignore[import-untyped]

from app.infrastructure.clock import Clock
from app.infrastructure.database import Database
from app.modules.notifications.service import deliver_sla
from app.modules.sla.scanner import SCAN_INTERVAL, scan_sla

TASK_NAME = "itoh.sla.scan"


def bind_sla_scan(application: Celery, database: Database, clock: Clock) -> None:
    def run_sla_scan() -> None:
        scan_sla(database, clock)
        deliver_sla(database, clock)

    application.task(name=TASK_NAME, ignore_result=True, shared=False)(run_sla_scan)
    application.conf.beat_schedule = {
        **(application.conf.beat_schedule or {}),
        "sla-periodic-scan": {
            "task": TASK_NAME,
            "schedule": SCAN_INTERVAL,
            "options": {"expires": SCAN_INTERVAL, "queue": "sla"},
        },
    }
