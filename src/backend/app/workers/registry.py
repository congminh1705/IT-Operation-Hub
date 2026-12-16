"""Register business outbox consumers with an optional reviewed index profile."""

import os
from functools import partial

from app.infrastructure.clock import Clock
from app.infrastructure.database import Database
from app.modules.automation.follow_up import REMINDER, REVIEW, follow_up
from app.modules.automation.intake import evaluate_ticket_event
from app.modules.automation.re_evaluation import PURPOSE, affected_work_handler
from app.modules.knowledge.indexing import (
    INDEX_PURPOSE,
    EmbeddingProfile,
    build_index_handler,
)
from app.modules.notifications.service import PURPOSES, consume_notification
from app.workers.transport import Consumer


def delivery_consumers(
    database: Database,
    clock: Clock,
    *,
    embedding: EmbeddingProfile | None = None,
) -> dict[str, Consumer]:
    ranker = None
    if (
        os.getenv("ITOH_LOCAL_AI") == "gemini"
        and database.engine.url.database == "itoh_local"
        and database.engine.url.host == "db"
    ):
        from local_runtime.ranking import local_ranker

        ranker = local_ranker(database, clock)
    affected = Consumer(
        "sla", affected_work_handler(database, clock, local_ranker=ranker)
    )
    consumers = {
        purpose: affected
        for purpose in (
            PURPOSE,
            "workforce.affected_work",
            "work_management.affected_work",
        )
    }
    consumers.update(
        {purpose: Consumer("sla", consume_notification) for purpose in PURPOSES}
    )
    consumers[REVIEW] = Consumer("sla", partial(follow_up, clock=clock))
    consumers[REMINDER] = Consumer("sla", partial(follow_up, clock=clock))
    consumers["ticket.intake_evaluation"] = Consumer(
        "ai", lambda db, event: evaluate_ticket_event(db, event, clock)
    )
    if embedding is not None:
        consumers[INDEX_PURPOSE] = Consumer(
            "index", build_index_handler(database, embedding, clock)
        )
    return consumers
