"""Scoped read results must never need a provider or retain detached facts."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_planning_inventory import CREATE
from test_private_assistant import CHATS
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.assets.catalog import AssetAssignment
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember


def test_read_tools_scope_and_history(database: Database) -> None:
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    requester, other, staff, admin = [
        TestClient(app, base_url=ORIGIN) for _ in range(4)
    ]
    requester_id, rh = actor(database, requester, "REQUESTER")
    _, oh = actor(database, other, "REQUESTER")
    tech_id, th = actor(database, staff, "TECHNICIAN")
    _, ah = actor(database, admin, "ADMIN")
    ticket = create_ticket(requester, rh, category, "Private synthetic title")
    other_ticket = create_ticket(other, oh, category, "Unrelated synthetic title")
    asset = command(
        admin,
        CREATE,
        ah,
        {
            "team_id": team,
            "code": "DEMO-LOOKUP",
            "serial": "synthetic-private-serial",
            "asset_type": "laptop",
            "state": "Under Repair",
            "source_ref": "demo",
            "source_version": 1,
        },
    )
    assert asset.status_code == 201, asset.text
    asset_id = UUID(asset.json()["id"])
    assignment = uuid4()
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech_id, active=True))
        db.add(
            AssetAssignment(
                id=assignment,
                asset_id=asset_id,
                holder_id=requester_id,
                assigned_at=datetime.now(UTC),
            )
        )

    def chat(client: TestClient, headers: dict[str, str]) -> str:
        result = command(client, CHATS, headers, {"visibility": "PUBLIC"})
        assert result.status_code == 201
        return f"{CHATS}/{result.json()['id']}/messages"

    def payload(kind: str, identifier: str, version: int) -> dict[str, Any]:
        return {
            "content": "Check current status.",
            "expectedVersion": version,
            "lookup": {"kind": kind, "id": identifier},
        }

    reader_chat = chat(requester, rh)
    staff_chat = chat(staff, th)
    denied = command(
        requester, reader_chat, rh, payload("ticket", other_ticket["id"], 1)
    )
    absent = command(requester, reader_chat, rh, payload("ticket", str(uuid4()), 2))
    assert denied.status_code == absent.status_code == 200
    for field in ("content", "question", "citations", "outcome"):
        assert denied.json()[field] == absent.json()[field]
    assert denied.json()["outcome"] == "NEEDS_INFORMATION"
    assert "Unrelated synthetic title" not in denied.text

    owned = command(requester, reader_chat, rh, payload("asset", str(asset_id), 3))
    assert owned.status_code == 200 and owned.json()["outcome"] == "ANSWER"
    assert (
        owned.json()["citations"][0]["source_reference"] == f"/api/v1/assets/{asset_id}"
    )
    assert "synthetic-private-serial" not in owned.text
    staff_request = payload("ticket", ticket["id"], 1)
    staff_key = {**th, "Idempotency-Key": "ticket-status"}
    supported = staff.post(staff_chat, headers=staff_key, json=staff_request)
    assert supported.status_code == 200 and supported.json()["outcome"] == "ANSWER"
    assert (
        supported.json()["citations"][0]["source_reference"]
        == f"/api/v1/tickets/{ticket['id']}"
    )
    assert "Private synthetic title" not in supported.text

    invalid = command(requester, reader_chat, rh, payload("sql", str(asset_id), 4))
    assert invalid.status_code == 422
    assert "sql" not in invalid.text
    with database.transaction() as db:
        db.get_one(TeamMember, (UUID(team), tech_id)).active = False
        db.get_one(AssetAssignment, assignment).returned_at = datetime.now(UTC)
    replay = staff.post(staff_chat, headers=staff_key, json=staff_request)
    assert replay.status_code == 200 and replay.json()["outcome"] == "NEEDS_INFORMATION"
    assert replay.json()["citations"] == []
    for client, url in ((staff, staff_chat), (requester, reader_chat)):
        history = client.get(url)
        assert history.status_code == 200
        assert all(
            item["outcome"] == "NEEDS_INFORMATION" and not item["citations"]
            for item in history.json()["items"]
        )
        assert "DEMO-LOOKUP" not in history.text
        assert history.headers["Cache-Control"] == "no-store"
