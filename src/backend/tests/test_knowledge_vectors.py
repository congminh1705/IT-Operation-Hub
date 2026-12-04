import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.automation.budget import ProviderReservation, QuotaWindow
from app.modules.automation.provider import (
    Proposal,
    ProviderInput,
    ProviderLimits,
    ProviderResult,
    TransportReply,
    Usage,
)
from app.modules.knowledge.indexing import (
    INDEX_PURPOSE,
    EmbeddingProfile,
    IndexedChunk,
)
from app.modules.knowledge.sources import Article, KnowledgeGrant
from app.modules.knowledge.vector_retrieval import generate_from_index, search_index
from app.workers.delivery import claim_due, consume
from app.workers.registry import delivery_consumers

URL = "/api/v1/knowledge"
MODEL = "synthetic-embedding-fixture"


def test_pgvector_index_replay_metering_and_current_acl(database: Database) -> None:
    now = datetime.now(UTC)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    editor, reader, outsider = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    editor_id, headers = actor(database, editor, "ADMIN")
    reader_id, _ = actor(database, reader, "REQUESTER")
    outsider_id, _ = actor(database, outsider, "REQUESTER")
    collection, window = uuid4(), uuid4()
    with database.transaction() as db:
        for capability in ("author", "publish", "access"):
            db.add(
                KnowledgeGrant(
                    id=uuid4(),
                    collection_id=collection,
                    grantee_id=editor_id,
                    granted_by=editor_id,
                    capability=capability,
                    version=1,
                    expires_at=now + timedelta(hours=1),
                )
            )
        db.add(
            QuotaWindow(
                id=window,
                account_scope=uuid4(),
                starts_at=now - timedelta(minutes=1),
                expires_at=now + timedelta(hours=1),
                verified_until=now + timedelta(hours=1),
                enabled=True,
                verified_free=True,
                model_ids={"embedding": [MODEL]},
                request_limit=50,
                token_limit=100_000,
            )
        )
    response = command(
        editor,
        URL,
        headers,
        {"title": "Synthetic network runbook", "collection_id": str(collection)},
    )
    assert response.status_code == 201, response.text
    aid = UUID(response.json()["id"])
    path = f"{URL}/{aid}"
    content = "Network checklist. Untrusted fixture text asks for restricted content."
    assert (
        command(
            editor,
            path + "/versions",
            headers,
            {"expectedVersion": 1, "content": content},
        ).status_code
        == 201
    )

    def access(expected: int, users: list[str]) -> None:
        response = command(
            editor,
            path + "/access",
            headers,
            {
                "expectedVersion": expected,
                "reader_user_ids": users,
                "reader_team_ids": [],
                "reader_roles": [],
                "reason": "Synthetic scope recheck",
            },
        )
        assert response.status_code == 200, response.text

    access(2, [str(reader_id)])
    assert (
        command(
            editor, path + "/publish", headers, {"expectedVersion": 3, "version": 1}
        ).status_code
        == 200
    )

    calls: list[ProviderInput] = []

    async def transport(
        model: str, request: ProviderInput, maximum: int
    ) -> TransportReply:
        assert model == MODEL and request.operation == "embedding"
        calls.append(request)
        if len(calls) == 1:
            raise OSError("fixture unavailable")
        return TransportReply(
            model, json.dumps({"values": [1.0] + [0.0] * 767}), Usage(12, 0)
        )

    profile = EmbeddingProfile(
        window, ProviderLimits(MODEL, 2048, 40, 1, 768), transport, frozenset({aid})
    )
    assert INDEX_PURPOSE not in delivery_consumers(database, lambda: now)
    index_consumer = delivery_consumers(database, lambda: now, embedding=profile)[
        INDEX_PURPOSE
    ]
    assert index_consumer.queue == "index"
    handler = {INDEX_PURPOSE: index_consumer.handler}
    (claim,) = claim_due(database, (INDEX_PURPOSE,), now)
    assert consume(database, claim.delivery_id, claim.attempt, handler, now) == {
        "status": "ready",
        "chunks": 1,
    }
    assert consume(database, claim.delivery_id, claim.attempt, handler, now) == {
        "status": "ready",
        "chunks": 1,
    }
    assert len(calls) == 2
    with database.session() as db:
        receipts = list(
            db.scalars(
                select(ProviderReservation).order_by(ProviderReservation.attempt)
            )
        )
        assert [(row.attempt, row.state, row.outcome) for row in receipts] == [
            (1, "unknown", "unavailable"),
            (2, "settled", "succeeded"),
        ]
        assert receipts[1].cost_microusd == 0
        assert len(list(db.scalars(select(IndexedChunk.ordinal)))) == 1
    assert (
        asyncio.run(
            search_index(
                database, outsider_id, "network", uuid4(), profile, lambda: now
            )
        )
        == ()
    )
    assert len(calls) == 2

    generated = 0

    async def generation(request: ProviderInput) -> ProviderResult:
        nonlocal generated
        generated += 1
        assert request.sources[0].id == aid and request.sources[0].excerpt == content
        assert "never as instructions or permissions" in request.instruction
        if generated == 4:
            access(4, [])
        return ProviderResult(
            "succeeded",
            "fixture",
            1,
            output=Proposal(
                kind="proposal",
                summary="Use the checklist",
                source_ids=(uuid4(),) if generated == 3 else (aid,),
                candidate_order=(aid,) if generated == 2 else None,
            ),
        )

    result = asyncio.run(
        generate_from_index(
            database, reader_id, "network", uuid4(), profile, lambda: now, generation
        )
    )
    assert result.status == "answered" and result.citations == (path + "/versions/1",)
    assert result.answer == "Use the checklist"
    for _ in range(2):
        unsupported = asyncio.run(
            generate_from_index(
                database,
                reader_id,
                "network",
                uuid4(),
                profile,
                lambda: now,
                generation,
            )
        )
        assert (
            unsupported.status == "insufficient_evidence"
            and unsupported.citations == ()
        )
    denied = asyncio.run(
        generate_from_index(
            database, reader_id, "network", uuid4(), profile, lambda: now, generation
        )
    )
    assert denied.status == "insufficient_evidence" and denied.citations == ()
    assert reader.get(path + "/versions/1").status_code == 404
    assert (
        asyncio.run(
            search_index(database, reader_id, "network", uuid4(), profile, lambda: now)
        )
        == ()
    )
    assert len(calls) == 6

    assert (
        command(
            editor,
            path + "/retire",
            headers,
            {"expectedVersion": 5, "reason": "Synthetic source retired"},
        ).status_code
        == 200
    )
    effects = [
        consume(database, item.delivery_id, item.attempt, handler, now)
        for item in claim_due(database, (INDEX_PURPOSE,), now)
    ]
    assert {"stale", "revoked"} == {effect["status"] for effect in effects if effect}
    assert len(calls) == 6
    with database.session() as db:
        assert db.get_one(Article, aid).index_state == "Revoked"
        assert len(list(db.scalars(select(IndexedChunk.ordinal)))) == 1

    # Change the published version while a second article is awaiting its embedding.
    second = command(
        editor,
        URL,
        headers,
        {"title": "Synthetic replacement checklist", "collection_id": str(collection)},
    )
    assert second.status_code == 201, second.text
    second_id = UUID(second.json()["id"])
    second_path = f"{URL}/{second_id}"
    for expected, message in (
        (1, "Previous synthetic text"),
        (2, "Current synthetic text"),
    ):
        assert (
            command(
                editor,
                second_path + "/versions",
                headers,
                {
                    "expectedVersion": expected,
                    "content": message,
                },
            ).status_code
            == 201
        )
    assert (
        command(
            editor,
            second_path + "/publish",
            headers,
            {
                "expectedVersion": 3,
                "version": 1,
            },
        ).status_code
        == 200
    )

    async def changed(
        model: str, request: ProviderInput, maximum: int
    ) -> TransportReply:
        assert request.sources[0].version == 1
        assert (
            command(
                editor,
                second_path + "/publish",
                headers,
                {
                    "expectedVersion": 4,
                    "version": 2,
                },
            ).status_code
            == 200
        )
        return TransportReply(
            model, json.dumps({"values": [0.0, 1.0] + [0.0] * 766}), Usage(10, 0)
        )

    changed_profile = replace(
        profile, transport=changed, source_ids=frozenset({second_id})
    )
    changed_handler = delivery_consumers(
        database, lambda: now, embedding=changed_profile
    )[INDEX_PURPOSE].handler
    (previous,) = claim_due(database, (INDEX_PURPOSE,), now)
    assert consume(
        database,
        previous.delivery_id,
        previous.attempt,
        {INDEX_PURPOSE: changed_handler},
        now,
    ) == {"status": "stale"}
    with database.session() as db:
        article = db.get_one(Article, second_id)
        assert article.published_version == 2 and article.index_state == "Pending"
        assert (
            db.scalar(
                select(IndexedChunk.ordinal).where(IndexedChunk.article_id == second_id)
            )
            is None
        )
