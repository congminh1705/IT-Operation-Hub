import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.assistant.service import AssistantProfile
from app.modules.assistant.storage import ChatTurn, Conversation, purge
from app.modules.auth.models import AuthSession
from app.modules.auth.service import AuthService
from app.modules.automation.budget import ProviderReservation, QuotaWindow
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
from app.modules.organization.models import TeamMember
from app.modules.tickets.models import Ticket
from app.workers.delivery import claim_due, consume

CHATS = "/api/v1/assistant/conversations"
CONFIG = "/api/v1/admin/assistant"
KNOWLEDGE = "/api/v1/knowledge"


def test_chat_owner_and_internal_scope(database: Database) -> None:
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    reader, technician, admin = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, reader_headers = actor(database, reader, "REQUESTER")
    tech, tech_headers = actor(database, technician, "TECHNICIAN")
    _, admin_headers = actor(database, admin, "ADMIN")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech, active=True))
    ticket = create_ticket(
        reader, reader_headers, category, "Synthetic chat scope ticket"
    )
    ticket_id = ticket["id"]
    inner = {"visibility": "INTERNAL", "ticket_id": ticket_id}
    assert command(reader, CHATS, reader_headers, inner).status_code == 404
    chat = command(technician, CHATS, tech_headers, inner)
    assert chat.status_code == 201, chat.text
    path = CHATS + "/" + chat.json()["id"]
    assert admin.get(path).status_code == 404
    assert admin.get(path + "/messages").status_code == 404
    assert (
        admin.delete(
            path, headers={**admin_headers, "Idempotency-Key": "foreign"}
        ).status_code
        == 404
    )
    assert technician.get(CHATS).json()["total"] == 1
    assert technician.get(path).headers["cache-control"] == "no-store"
    assert reader.get(CHATS).json()["total"] == 0

    with database.transaction() as db:
        db.get_one(TeamMember, (UUID(team), tech)).active = False
    assert technician.get(path).status_code == 404
    assert technician.get(CHATS).json()["total"] == 0
    assert (
        technician.delete(
            path, headers={**tech_headers, "Idempotency-Key": "delete"}
        ).status_code
        == 204
    )
    assert (
        technician.delete(
            path, headers={**tech_headers, "Idempotency-Key": "delete"}
        ).status_code
        == 204
    )
    with database.transaction() as db:
        purge(db, datetime.now(UTC) + timedelta(days=31))
    with database.session() as db:
        assert db.get(Ticket, UUID(ticket_id)) is not None
        assert db.get(Conversation, UUID(chat.json()["id"])) is None


def test_disabled_or_unverified_assistant_preserves_native_work(
    database: Database,
) -> None:
    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, owner = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    _, headers = actor(database, admin, "ADMIN")
    _, owner_headers = actor(database, owner, "REQUESTER")
    assert owner.get(CONFIG).status_code == 403
    assert admin.get(CONFIG).json() == {
        "version": 1,
        "enabled": False,
        "provider_configured": False,
        "available": False,
    }
    invalid = admin.patch(
        CONFIG,
        headers={**headers, "Idempotency-Key": "enable"},
        json={
            "expectedVersion": 1,
            "enabled": True,
            "reason": "Verify synthetic pilot",
        },
    )
    assert invalid.status_code == 409
    chat = command(owner, CHATS, owner_headers, {"visibility": "PUBLIC"})
    assert chat.status_code == 201, chat.text
    path = CHATS + "/" + chat.json()["id"]
    request = {"expectedVersion": 1, "content": "How do I check network connectivity?"}
    assert command(owner, path + "/messages", owner_headers, request).status_code == 503
    assert create_ticket(
        owner, owner_headers, category, "Native form remains available"
    )["id"]
    assert owner.get(path + "/messages").json()["total"] == 0


def test_source_recheck_and_metered_assistant_replay(database: Database) -> None:
    now = datetime.now(UTC)
    auth = AuthService(database, clock=lambda: now)
    app = create_app(auth, SETTINGS)
    original_admin, original_reader = [
        TestClient(app, base_url=ORIGIN) for _ in range(2)
    ]
    admin_id, admin_headers = actor(database, original_admin, "ADMIN")
    reader_id, reader_headers = actor(database, original_reader, "REQUESTER")
    collection, window = uuid4(), uuid4()
    model, gen_model = "fixture-assistant-embedding", "fixture-assistant-generation"
    with database.transaction() as db:
        for capability in ("author", "publish", "access"):
            db.add(
                KnowledgeGrant(
                    id=uuid4(),
                    collection_id=collection,
                    grantee_id=admin_id,
                    granted_by=admin_id,
                    capability=capability,
                    version=1,
                    expires_at=now + timedelta(hours=2),
                )
            )
        db.add(
            QuotaWindow(
                id=window,
                account_scope=uuid4(),
                starts_at=now - timedelta(minutes=1),
                expires_at=now + timedelta(hours=1),
                verified_until=now + timedelta(hours=1),
                verified_free=True,
                enabled=True,
                model_ids={"embedding": [model], "generation": [gen_model]},
                request_limit=100,
                token_limit=200_000,
            )
        )
    result = command(
        original_admin,
        KNOWLEDGE,
        admin_headers,
        {"collection_id": str(collection), "title": "Synthetic guidance"},
    )
    assert result.status_code == 201, result.text
    aid = UUID(result.json()["id"])
    path = KNOWLEDGE + "/" + str(aid)
    assert (
        command(
            original_admin,
            path + "/versions",
            admin_headers,
            {
                "expectedVersion": 1,
                "content": "Inspect the synthetic network checklist.",
            },
        ).status_code
        == 201
    )

    def update_acl(expected: int, roles: list[str]) -> None:
        response = command(
            original_admin,
            path + "/access",
            admin_headers,
            {
                "expectedVersion": expected,
                "reader_user_ids": [],
                "reader_team_ids": [],
                "reader_roles": roles,
                "reason": "Synthetic ACL change",
            },
        )
        assert response.status_code == 200, response.text

    update_acl(2, ["REQUESTER"])
    assert (
        command(
            original_admin,
            path + "/publish",
            admin_headers,
            {"expectedVersion": 3, "version": 1},
        ).status_code
        == 200
    )

    async def embedding(
        model_id: str, request: ProviderInput, cap: int
    ) -> TransportReply:
        assert model_id == model
        return TransportReply(
            model_id, json.dumps({"values": [1.0] + [0.0] * 767}), Usage(10, 0)
        )

    embeddings = EmbeddingProfile(
        window, ProviderLimits(model, 2048, 32, 1, 768), embedding, frozenset({aid})
    )
    (claim,) = claim_due(database, (INDEX_PURPOSE,), now)
    assert consume(
        database,
        claim.delivery_id,
        claim.attempt,
        {
            INDEX_PURPOSE: build_index_handler(database, embeddings, lambda: now),
        },
        now,
    ) == {"status": "ready", "chunks": 1}

    calls = 0

    async def generation(
        model_id: str, request: ProviderInput, cap: int
    ) -> TransportReply:
        nonlocal calls
        calls += 1
        assert request.sources[0].id == aid
        if calls == 2:
            raise OSError("fixture provider outage")
        if calls == 4:
            update_acl(4, [])
        return TransportReply(
            model_id,
            json.dumps(
                {
                    "kind": "proposal",
                    "summary": '<img src="https://fixture.invalid/x">'
                    if calls == 3
                    else "Use the checklist.",
                    "source_ids": [str(aid)],
                }
            ),
            Usage(20, 6),
        )

    profile = AssistantProfile(
        embeddings,
        ProviderLimits(gen_model, 4096, 64, 1),
        generation,
        frozenset({reader_id}),
        True,
    )
    pilot = create_app(auth, SETTINGS, assistant_profile=profile)
    admin = TestClient(pilot, base_url=ORIGIN, cookies=dict(original_admin.cookies))
    reader = TestClient(pilot, base_url=ORIGIN, cookies=dict(original_reader.cookies))
    enabled = admin.patch(
        CONFIG,
        headers={**admin_headers, "Idempotency-Key": "enable"},
        json={
            "expectedVersion": 1,
            "enabled": True,
            "reason": "Enable synthetic fixture",
        },
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["available"] is True
    created = command(reader, CHATS, reader_headers, {"visibility": "PUBLIC"})
    assert created.status_code == 201, created.text
    url = CHATS + "/" + created.json()["id"] + "/messages"

    invalid = reader.post(
        url,
        headers={**reader_headers, "Idempotency-Key": "unsafe"},
        json={"expectedVersion": 1, "content": "token=synthetic-secret"},
    )
    assert invalid.status_code == 422 and "synthetic-secret" not in invalid.text
    first = reader.post(
        url,
        headers={**reader_headers, "Idempotency-Key": "first"},
        json={"expectedVersion": 1, "content": "Explain the checklist."},
    )
    assert first.status_code == 200, first.text
    assert first.json()["outcome"] == "ANSWER"
    surface = first.json()["surface"]["createSurface"]
    assert (
        surface["surfaceId"] == f"{created.json()['id']}-{first.json()['message_id']}"
    )
    assert surface["components"][0]["children"] == ["Message", "Sources"]
    assert first.json()["citations"][0]["source_reference"] == path + "/versions/1"
    assert first.headers["cache-control"] == "no-store"
    replay = reader.post(
        url,
        headers={**reader_headers, "Idempotency-Key": "first"},
        json={"expectedVersion": 1, "content": "Explain the checklist."},
    )
    assert replay.json() == first.json() and calls == 1

    report_calls = 0

    async def explain_report(
        model_id: str, request: ProviderInput, cap: int
    ) -> TransportReply:
        nonlocal report_calls
        report_calls += 1
        source = request.sources[0]
        assert source.excerpt == "MET08\nNo data for the selected filters."
        return TransportReply(
            model_id,
            json.dumps(
                {
                    "kind": "proposal",
                    "summary": (
                        "No data for the selected filters."
                        if report_calls == 1
                        else "Fabricated result: 999 seconds."
                    ),
                    "source_ids": [str(source.id)],
                }
            ),
            Usage(20, 6),
        )

    report_pilot = create_app(
        auth,
        SETTINGS,
        assistant_profile=replace(
            profile,
            transport=explain_report,
            demo_accounts=frozenset({admin_id}),
            synthetic_report_database=True,
        ),
    )
    report_admin = TestClient(
        report_pilot, base_url=ORIGIN, cookies=dict(admin.cookies)
    )
    report_chat = command(report_admin, CHATS, admin_headers, {"visibility": "PUBLIC"})
    assert report_chat.status_code == 201, report_chat.text
    report_url = f"{CHATS}/{report_chat.json()['id']}/messages"
    for version in (1, 2):
        report_response = command(
            report_admin,
            report_url,
            admin_headers,
            {
                "expectedVersion": version,
                "content": "mean resolution",
                "report_filters": {},
            },
        )
        assert report_response.status_code == 200, report_response.text
        assert "No data for the selected filters." in report_response.text
        assert (
            "Mean active resolution (seconds): —" in report_response.json()["content"]
        )
        assert "Fabricated result" not in report_response.text
        assert report_response.json()["report"]["facts"]["mean_active_seconds"] is None
        assert "{" not in report_response.json()["content"]
    assert report_calls == 2

    outage = command(
        reader,
        url,
        reader_headers,
        {"expectedVersion": 2, "content": "Explain the checklist."},
    )
    assert outage.status_code == 200 and outage.json()["outcome"] == "REFUSED"
    unsafe_output = command(
        reader,
        url,
        reader_headers,
        {"expectedVersion": 3, "content": "Explain the checklist."},
    )
    assert (
        unsafe_output.status_code == 200
        and unsafe_output.json()["outcome"] == "REFUSED"
    )
    assert "fixture.invalid" not in unsafe_output.text
    revoked = command(
        reader,
        url,
        reader_headers,
        {"expectedVersion": 4, "content": "Explain the checklist."},
    )
    assert revoked.status_code == 200 and revoked.json()["citations"] == []
    assert revoked.json()["outcome"] != "ANSWER"
    history = reader.get(url).json()
    assert history["total"] == 4
    assert all(
        item["outcome"] != "ANSWER" and item["citations"] == []
        for item in history["items"]
    )
    assert calls == 4
    assert reader.get(path + "/versions/1").status_code == 404

    with database.session() as db:
        receipts = list(db.scalars(select(ProviderReservation)))
        assert len(receipts) == 11 and all(r.window_id == window for r in receipts)
        assert sum(r.state == "unknown" for r in receipts) == 1
        assert all(r.cost_microusd in (None, 0) for r in receipts)
    now += timedelta(days=31)
    assert reader.get(url).status_code == 401
    with database.transaction() as db:
        session = db.scalars(
            select(AuthSession).where(AuthSession.account_id == reader_id)
        ).one()
        session.idle_until = now + timedelta(minutes=30)
        session.expires_at = now + timedelta(hours=1)
    assert reader.get(url).json()["total"] == 0
    with database.transaction() as db:
        purge(db, now)
    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(ChatTurn)) == 0
