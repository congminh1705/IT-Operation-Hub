"""Guarded local INT-05 review app; synthetic accounts and provider only."""

import json
import os
import re
import sys
from uuid import uuid4

import uvicorn
from real_auth_browser import database, serve
from sqlalchemy import make_url, select
from sqlalchemy.schema import CreateSchema

from app.infrastructure.database import create_database_engine
from app.main import create_app
from app.modules.assistant.service import AssistantProfile
from app.modules.auth.http import AuthSettings
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.automation.budget import QuotaWindow
from app.modules.automation.provider import (
    ProviderInput,
    ProviderLimits,
    TransportReply,
    Usage,
)
from app.modules.knowledge.indexing import EmbeddingProfile
from app.modules.knowledge.sources import Article
from app.modules.tickets.models import Ticket


def guard() -> str:
    schema = os.environ["ITOH_REAL_E2E_SCHEMA"]
    assert re.fullmatch(r"int01_review_int05_[a-z0-9_]+", schema)
    url = make_url(os.environ["ITOH_TEST_DATABASE_URL"])
    assert url.host == "127.0.0.1" and url.port == 55433
    return schema


def resume() -> None:
    db = database()
    with db.session() as session:
        article = session.scalars(
            select(Article).where(Article.title == "INT05 synthetic cited checklist")
        ).one()
        window = session.scalars(select(QuotaWindow)).one()
        accounts = frozenset(session.scalars(select(Account.id)))
        ticket = session.scalars(
            select(Ticket).where(Ticket.title == "INT05 synthetic draft handoff ticket")
        ).one()
        article_id, window_id, ticket_id = article.id, window.id, ticket.id

    async def embedding(model: str, request: ProviderInput, cap: int) -> TransportReply:
        return TransportReply(
            model, json.dumps({"values": [1.0] + [0.0] * 767}), Usage(10, 0)
        )

    async def generation(
        model: str, request: ProviderInput, cap: int
    ) -> TransportReply:
        return TransportReply(
            model,
            json.dumps(
                {
                    "kind": "proposal",
                    "summary": "Use the synthetic checklist.",
                    "source_ids": [str(request.sources[0].id)],
                }
            ),
            Usage(20, 6),
        )

    embed = EmbeddingProfile(
        window_id,
        ProviderLimits("fixture-int05-embedding", 2048, 32, 1, 768),
        embedding,
        frozenset({article_id}),
    )
    profile = AssistantProfile(
        embed,
        ProviderLimits("fixture-int05-generation", 4096, 64, 1),
        generation,
        accounts,
        True,
        frozenset({ticket_id}),
    )
    application = create_app(
        AuthService(db),
        AuthSettings(frozenset({"http://127.0.0.1:3101"}), secure_cookies=False),
        assistant_profile=profile,
    )
    uvicorn.run(application, host="127.0.0.1", port=8101, log_level="warning")


if __name__ == "__main__":
    schema = guard()
    if sys.argv[1:] == ["schema"]:
        engine = create_database_engine(os.environ["ITOH_TEST_DATABASE_URL"])
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        engine.dispose()
    elif sys.argv[1:] == ["bootstrap"]:
        os.environ["ITOH_REAL_E2E_VERIFICATION"] = str(uuid4())
        os.environ["ITOH_REAL_E2E_TICKETS"] = "1"
        os.environ["ITOH_REAL_E2E_KNOWLEDGE"] = "1"
        os.environ["ITOH_INT05_PROVIDER_FIXTURE"] = "1"
        serve()
    elif sys.argv[1:] == ["serve"]:
        resume()
    else:
        raise SystemExit(
            "Use schema, bootstrap (once), serve (resume). Synthetic provider only."
        )
