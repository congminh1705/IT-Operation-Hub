"""Isolated synthetic provider for native INT-05 browser evidence, never a live call."""

import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.assistant.service import AssistantProfile
from app.modules.attachments.storage import PrivateStorage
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
from app.modules.knowledge.indexing import (
    INDEX_PURPOSE,
    EmbeddingProfile,
    build_index_handler,
)
from app.modules.knowledge.sources import KnowledgeGrant
from app.workers.delivery import claim_due, consume


def configure(database: Database, auth: AuthService, settings: AuthSettings, storage: PrivateStorage | None) -> FastAPI:
    assert os.environ["ITOH_REAL_E2E_SCHEMA"].startswith("int01_")
    now = datetime.now(UTC)
    collection, window = uuid4(), uuid4()
    embedding_model, generation_model = (
        "fixture-int05-embedding",
        "fixture-int05-generation",
    )
    with database.transaction() as db:
        people = {row.role: row.id for row in db.scalars(select(Account))}
        for capability in ("author", "publish", "access"):
            db.add(
                KnowledgeGrant(
                    id=uuid4(),
                    collection_id=collection,
                    grantee_id=people["ADMIN"],
                    granted_by=people["ADMIN"],
                    capability=capability,
                    version=1,
                    expires_at=now + timedelta(hours=8),
                )
            )
        db.add(
            QuotaWindow(
                id=window,
                account_scope=uuid4(),
                starts_at=now - timedelta(minutes=1),
                expires_at=now + timedelta(hours=8),
                verified_until=now + timedelta(hours=8),
                verified_free=True,
                enabled=True,
                model_ids={
                    "embedding": [embedding_model],
                    "generation": [generation_model],
                },
                request_limit=100,
                token_limit=200000,
            )
        )
    app = create_app(auth, settings, attachment_storage=storage)
    admin = TestClient(app, base_url="http://127.0.0.1:3101")
    origin = {"Origin": "http://127.0.0.1:3101"}
    token = admin.get("/api/v1/auth/csrf?purpose=login").json()["csrf_token"]
    login = admin.post(
        "/api/v1/auth/login",
        json={
            "email": "admin@integration.invalid",
            "password": os.environ["ITOH_REAL_E2E_PASSWORD"],
        },
        headers={**origin, "X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
    )
    assert login.status_code == 200, login.text

    def command(path: str, body: dict[str, Any], method: str = "POST") -> dict[str, Any]:
        token = admin.get("/api/v1/auth/csrf").json()["csrf_token"]
        reply = admin.request(
            method,
            "/api/v1" + path,
            json=body,
            headers={**origin, "X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
        )
        assert reply.status_code in (200, 201), reply.text
        payload = reply.json()
        assert isinstance(payload, dict)
        return payload

    article = command(
        "/knowledge",
        {"collection_id": str(collection), "title": "INT05 synthetic cited checklist"},
    )
    article_id = UUID(article["id"])
    path = "/knowledge/" + str(article_id)
    command(
        path + "/versions",
        {"expectedVersion": 1, "content": "Inspect the synthetic network checklist."},
    )
    command(
        path + "/access",
        {
            "expectedVersion": 2,
            "reader_user_ids": [],
            "reader_team_ids": [],
            "reader_roles": ["REQUESTER", "TECHNICIAN"],
            "reason": "Synthetic native browser evidence",
        },
    )
    command(path + "/publish", {"expectedVersion": 3, "version": 1})
    category = admin.get("/api/v1/lookups?kind=ticket_categories").json()["items"][0]
    ticket = command(
        "/tickets",
        {
            "title": "INT05 synthetic draft handoff ticket",
            "description": "Synthetic native composer evidence",
            "category_id": category["id"],
            "type": "INCIDENT",
            "impact": "MEDIUM",
            "urgency": "MEDIUM",
        },
    )
    command(
        f"/tickets/{ticket['id']}/assignment",
        {
            "expectedVersion": ticket["version"],
            "team_id": ticket["team_id"],
            "assignee_id": str(people["TECHNICIAN"]),
            "reason": "Synthetic native draft handoff assignment",
        },
    )

    async def embed(model: str, request: ProviderInput, cap: int) -> TransportReply:
        return TransportReply(
            model, json.dumps({"values": [1.0] + [0.0] * 767}), Usage(10, 0)
        )

    embedding = EmbeddingProfile(
        window,
        ProviderLimits(embedding_model, 2048, 32, 1, 768),
        embed,
        frozenset({article_id}),
    )
    (claim,) = claim_due(database, (INDEX_PURPOSE,), datetime.now(UTC))
    effect = consume(
            database,
            claim.delivery_id,
            claim.attempt,
            {
                INDEX_PURPOSE: build_index_handler(
                    database, embedding, lambda: datetime.now(UTC)
                )
            },
            datetime.now(UTC),
        )
    assert effect is not None and effect["status"] == "ready"
    calls = 0

    async def generate(model: str, request: ProviderInput, cap: int) -> TransportReply:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("Synthetic provider outage; no external network")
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

    profile = AssistantProfile(
        embedding,
        ProviderLimits(generation_model, 4096, 64, 1),
        generate,
        frozenset(people.values()),
        True,
        frozenset({UUID(ticket["id"])}),
    )
    application = create_app(
        auth, settings, attachment_storage=storage, assistant_profile=profile
    )
    pilot = TestClient(
        application, base_url="http://127.0.0.1:3101", cookies=dict(admin.cookies)
    )
    token = pilot.get("/api/v1/auth/csrf").json()["csrf_token"]
    enabled = pilot.patch(
        "/api/v1/admin/assistant",
        json={
            "expectedVersion": 1,
            "enabled": True,
            "reason": "Synthetic native browser provider, not live Gemini",
        },
        headers={**origin, "X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
    )
    assert enabled.status_code == 200, enabled.text
    return application
