import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from test_organization import ORIGIN, SETTINGS, actor
from test_private_assistant import CHATS, CONFIG
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.assistant.service import AssistantProfile
from app.modules.auth.service import AuthService
from app.modules.automation.budget import QuotaWindow
from app.modules.automation.provider import (
    ProviderInput,
    ProviderLimits,
    TransportReply,
    Usage,
)
from app.modules.knowledge.indexing import EmbeddingProfile, IndexedChunk
from app.modules.knowledge.sources import Article, ArticleVersion
from app.modules.organization.models import TeamMember
from app.modules.tickets.models import Ticket, TicketComment


def test_ticket_draft_audience_handoff_native_send_and_revocation(
    database: Database,
) -> None:
    now = datetime.now(UTC)
    auth = AuthService(database, clock=lambda: now)
    app = create_app(auth, SETTINGS)
    owner, tech, admin = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, rh = actor(database, owner, "REQUESTER")
    tech_id, th = actor(database, tech, "TECHNICIAN")
    admin_id, ah = actor(database, admin, "ADMIN")
    category, raw_team = prepare_catalog(database)
    team = UUID(raw_team)
    ticket = create_ticket(owner, rh, category, "Synthetic troubleshooting")
    tid = UUID(ticket["id"])
    url = f"/api/v1/tickets/{tid}/comments"
    kid, window = uuid4(), uuid4()
    model, embed_model = "synthetic-ticket-generation", "synthetic-ticket-embedding"
    digest = sha256(b"Fixture").hexdigest()
    with database.transaction() as db:
        db.add(TeamMember(team_id=team, account_id=tech_id, active=True))
        row = db.get_one(Ticket, tid)
        row.status = "Pending"
        row.assignee_id = tech_id
        db.add(
            QuotaWindow(
                id=window,
                account_scope=uuid4(),
                starts_at=now - timedelta(minutes=1),
                expires_at=now + timedelta(hours=1),
                verified_until=now + timedelta(hours=1),
                verified_free=True,
                enabled=True,
                model_ids={"generation": [model], "embedding": [embed_model]},
                request_limit=50,
                token_limit=100000,
            )
        )
        db.add(
            Article(
                id=kid,
                collection_id=uuid4(),
                owner_id=admin_id,
                title="Fixture",
                revision=1,
                published_version=1,
                index_revision=1,
                index_state="Ready",
                index_model=embed_model,
                acl={"users": [], "roles": [], "teams": []},
            )
        )
        db.flush()
        db.add(
            ArticleVersion(
                article_id=kid,
                version=1,
                content="Fixture",
                digest=digest,
                authored_by=admin_id,
                published_by=admin_id,
                published_at=now,
            )
        )
        db.flush()
        db.add(
            IndexedChunk(
                article_id=kid,
                index_revision=1,
                model_id=embed_model,
                parser_revision=1,
                ordinal=0,
                source_version=1,
                start_offset=0,
                end_offset=7,
                digest=digest,
                excerpt="Fixture",
                vector="[1," + ",".join(["0"] * 767) + "]",
            )
        )
    assert (
        command(
            tech,
            url,
            th,
            {"content": "Private operations note", "visibility": "INTERNAL"},
        ).status_code
        == 201
    )

    async def never_embed(
        model_id: str, request: ProviderInput, cap: int
    ) -> TransportReply:
        raise AssertionError("Ticket summary does not need embeddings")

    calls = 0

    async def generate(
        model_id: str, request: ProviderInput, cap: int
    ) -> TransportReply:
        nonlocal calls
        calls += 1
        assert model_id == model
        (source,) = request.sources
        assert source.id == tid
        assert ("Private operations note" in source.excerpt) == (calls >= 3)
        if calls == 4:
            with database.transaction() as db:
                db.get_one(TeamMember, (team, tech_id)).active = False
        return TransportReply(
            model_id,
            json.dumps(
                {
                    "kind": "proposal",
                    "summary": "Check the connection.",
                    "source_ids": [str(tid)],
                }
            ),
            Usage(40, 8),
        )

    embedding = EmbeddingProfile(
        window,
        ProviderLimits(embed_model, 2048, 40, 1, 768),
        never_embed,
        frozenset({kid}),
    )
    profile = AssistantProfile(
        embedding,
        ProviderLimits(model, 14000, 100, 2),
        generate,
        frozenset({tech_id, UUID(ticket["requester_id"])}),
        True,
        frozenset({tid}),
    )
    enabled_app = create_app(auth, SETTINGS, assistant_profile=profile)
    owner = TestClient(enabled_app, base_url=ORIGIN, cookies=dict(owner.cookies))
    tech = TestClient(enabled_app, base_url=ORIGIN, cookies=dict(tech.cookies))
    admin = TestClient(enabled_app, base_url=ORIGIN, cookies=dict(admin.cookies))
    settings = admin.patch(
        CONFIG,
        headers={**ah, "Idempotency-Key": "enable-ticket"},
        json={
            "expectedVersion": 1,
            "enabled": True,
            "reason": "Enable synthetic ticket fixture",
        },
    )
    assert settings.status_code == 200, settings.text

    def chat(client: TestClient, headers: dict[str, str], visibility: str) -> str:
        created = command(
            client, CHATS, headers, {"visibility": visibility, "ticket_id": str(tid)}
        )
        assert created.status_code == 201, created.text
        return f"{CHATS}/{created.json()['id']}"

    def run(
        client: TestClient,
        path: str,
        headers: dict[str, str],
        action: str,
        version: int = 1,
    ) -> Response:
        return command(
            client,
            path + "/messages",
            headers,
            {
                "content": "Prepare private guidance.",
                "ticket_action": action,
                "expectedVersion": version,
            },
        )

    own = chat(owner, rh, "PUBLIC")
    assert run(owner, own, rh, "reply_draft").status_code == 404
    summary = run(owner, own, rh, "summary")
    assert summary.status_code == 200 and summary.json()["outcome"] == "ANSWER", (
        summary.text
    )
    public = chat(tech, th, "PUBLIC")
    internal = chat(tech, th, "INTERNAL")
    pub = run(tech, public, th, "reply_draft")
    assert pub.status_code == 200 and pub.json()["outcome"] == "DRAFT", pub.text
    note = run(tech, internal, th, "reply_draft")
    assert note.status_code == 200 and note.json()["outcome"] == "DRAFT", note.text

    def handoff(path: str, turn: str, visibility: str, text: str = "") -> Response:
        return tech.post(
            path + "/draft-handoff",
            headers=th,
            json={
                "turn_id": turn,
                "visibility": visibility,
                "composer_text": text,
            },
        )

    assert handoff(internal, note.json()["message_id"], "PUBLIC").status_code == 409
    assert (
        handoff(
            public, pub.json()["message_id"], "PUBLIC", "Existing editor text"
        ).status_code
        == 409
    )
    inserted = handoff(public, pub.json()["message_id"], "PUBLIC")
    assert inserted.status_code == 200, inserted.text
    assert inserted.json()["expected_composer_text"] == ""
    assert inserted.json()["submit_path"] == url
    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(TicketComment)) == 1
        row = db.get_one(Ticket, tid)
        assert row.status == "Pending" and row.first_response_at is None

    actual = command(
        tech, url, th, {"content": "Edited by the technician.", "visibility": "PUBLIC"}
    )
    assert actual.status_code == 201, actual.text
    with database.session() as db:
        row = db.get_one(Ticket, tid)
        assert row.first_response_at is not None and row.status == "Pending"
    assert handoff(public, pub.json()["message_id"], "PUBLIC").status_code == 404
    assert run(tech, internal, th, "summary", 2).status_code == 404
    assert calls == 4
    assert tech.get(internal + "/messages").status_code == 404
