"""Bind explicit business consumers to the Celery transport."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from celery import Celery  # type: ignore[import-untyped]

from app.infrastructure.database import Database
from app.workers.delivery import Claim, Effect, Handler, consume, publish_due


@dataclass(frozen=True)
class Consumer:
    queue: str
    handler: Handler


def bind_delivery(
    application: Celery,
    database: Callable[[], Database],
    consumers: Mapping[str, Consumer],
) -> None:
    """Register the dispatcher and worker with a trusted server-owned registry."""
    if not consumers:
        return
    queues = {queue.name for queue in application.conf.task_queues}
    routes = {purpose: consumer.queue for purpose, consumer in consumers.items()}
    if not set(routes.values()) <= queues:
        raise ValueError("Outbox consumers must use a configured queue.")
    handlers = {purpose: consumer.handler for purpose, consumer in consumers.items()}
    task_name = "itoh.outbox.consume"

    def deliver(delivery_id: str, attempt: int) -> Effect | None:
        return consume(database(), UUID(delivery_id), attempt, handlers, datetime.now(UTC))

    application.task(name=task_name, acks_late=True, reject_on_worker_lost=True)(deliver)

    def dispatch() -> None:
        def publish(queue: str, claim: Claim) -> None:
            application.send_task(
                task_name, args=[str(claim.delivery_id), claim.attempt], queue=queue,
                retry=False,
            )

        publish_due(database(), routes, publish, datetime.now(UTC))

    application.task(name="itoh.outbox.dispatch")(dispatch)

    application.conf.beat_schedule = {
        **(application.conf.beat_schedule or {}),
        "outbox-dispatch": {"task": "itoh.outbox.dispatch", "schedule": 5.0},
    }
