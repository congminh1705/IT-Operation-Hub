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
