from base64 import b64encode
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from starlette.types import Message, Receive, Scope, Send
from test_organization import ORIGIN, SETTINGS, actor
from test_planning_inventory import CREATE
from test_private_assistant import CHATS
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.infrastructure.models import DomainEvent
from app.main import create_app
from app.modules.attachments.service import Attachment
from app.modules.attachments.storage import LocalStorage
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.tickets.models import Ticket

DRAFTS = "/api/v1/assistant/ticket-drafts"
FILE = {
    "filename": "evidence.pdf",
    "media_type": "application/pdf",
    "content_base64": b64encode(b"%PDF-1.4\nExample\n%%EOF").decode(),
}


def private_chat(client: TestClient, headers: dict[str, str]) -> str:
    result = command(client, CHATS, headers, {"visibility": "PUBLIC"})
    assert result.status_code == 201, result.text
    return str(result.json()["id"])


def approval(preview: dict[str, Any], files: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "expectedVersion": preview["version"],
        "preview_digest": preview["preview_digest"],
        "confirmed": True,
        "files": files or [],
    }


def test_preview_edit_and_native_confirmation_reconcile(
    database: Database, tmp_path: Path
) -> None:
    category, _ = prepare_catalog(database)
    app = create_app(
        AuthService(database), SETTINGS, attachment_storage=LocalStorage(tmp_path)
    )
    candidate, outsider = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    user_id, headers = actor(database, candidate, "REQUESTER")
    _, other_headers = actor(database, outsider, "REQUESTER")
    conversation_id = private_chat(candidate, headers)
    ticket = ticket_payload(category)
    replaced = {
        **FILE,
        "content_base64": b64encode(b"%PDF-1.4\nDifferent\n%%EOF").decode(),
    }
    invalid = command(
        candidate,
        DRAFTS,
        headers,
        {
            "conversation_id": conversation_id,
            "ticket": ticket,
            "files": [{**FILE, "filename": "forged.svg"}],
        },
    )
    assert invalid.status_code == 422
    forged_priority = command(
        candidate,
        DRAFTS,
        headers,
        {"conversation_id": conversation_id, "ticket": {**ticket, "priority": "P1"}},
    )
    assert forged_priority.status_code == 422
    first = command(
        candidate,
        DRAFTS,
        headers,
        {"conversation_id": conversation_id, "ticket": ticket, "files": [FILE]},
    )
    assert first.status_code == 201, first.text
    previous = first.json()
    assert previous["priority"] == "P2"
    assert "content_base64" not in first.text
    url = f"{DRAFTS}/{previous['id']}"
    assert outsider.get(url + "/outcome").status_code == 404
    assert (
        command(
            outsider, url + "/confirm", other_headers, approval(previous, [FILE])
        ).status_code
        == 404
    )
    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == 0
        assert (
            db.scalar(
                select(func.count())
                .select_from(DomainEvent)
                .where(DomainEvent.event_type == "ticket.created")
            )
            == 0
        )
    assert not list(tmp_path.iterdir())

    changed = candidate.patch(
        url,
        headers={**headers, "Idempotency-Key": "edit-preview"},
        json={
            "expectedVersion": 1,
            "ticket": {**ticket, "title": "Updated exact preview"},
            "files": [FILE],
        },
    )
    assert changed.status_code == 200, changed.text
    current = changed.json()
    assert (
        current["version"] == 2
        and current["preview_digest"] != previous["preview_digest"]
    )
    assert (
        command(
            candidate, url + "/confirm", headers, approval(previous, [FILE])
        ).status_code
        == 409
    )
    assert (
        command(
            candidate, url + "/confirm", headers, approval(current, [replaced])
        ).status_code
        == 409
    )
    assert (
        command(
            candidate,
            url + "/confirm",
            headers,
            {**approval(current, [FILE]), "confirmed": 1},
        ).status_code
        == 422
    )
    request = approval(current, [FILE])
    key = {**headers, "Idempotency-Key": "confirm-once"}

    class InterruptedStorage(LocalStorage):
        def put(self, key: UUID, content: bytes, media_type: str) -> None:
            super().put(key, content, media_type)
            raise OSError("Partial fixture write")

    interrupted_app = create_app(
        AuthService(database), SETTINGS, attachment_storage=InterruptedStorage(tmp_path)
    )
    interrupted = TestClient(
        interrupted_app, base_url=ORIGIN, cookies=dict(candidate.cookies)
    )
    failed = interrupted.post(url + "/confirm", headers=key, json=request)
    assert failed.status_code == 503, failed.text
    assert not list(tmp_path.iterdir())
    assert candidate.get(url + "/outcome").status_code == 404
    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == 0

    async def drop_response(scope: Scope, receive: Receive, send: Send) -> None:
        async def discard(message: Message) -> None:
            if message["type"] == "http.response.start":
                assert message["status"] == 201
                raise TimeoutError("Synthetic response loss after commit")

        await app(scope, receive, discard)

    lost = TestClient(drop_response, base_url=ORIGIN, cookies=dict(candidate.cookies))
    with pytest.raises(TimeoutError, match="response loss"):
        lost.post(url + "/confirm", headers=key, json=request)
    result = candidate.get(url + "/outcome")
    assert result.status_code == 200, result.text
    resource = result.json()
    assert resource["title"] == "Updated exact preview" and resource[
        "requester_id"
    ] == str(user_id)
    assert resource["priority"] == current["priority"]
    assert (
        candidate.post(url + "/confirm", headers=key, json=request).json()["id"]
        == resource["id"]
    )
    assert (
        command(candidate, url + "/confirm", headers, request).json()["id"]
        == resource["id"]
    )
    assert (
        candidate.post(
            url + "/confirm", headers=key, json=approval(current, [replaced])
        ).status_code
        == 409
    )
    assert (
        command(
            candidate, url + "/confirm", headers, approval(current, [replaced])
        ).status_code
        == 409
    )

    assert (
        candidate.delete(
            f"{CHATS}/{conversation_id}",
            headers={**headers, "Idempotency-Key": "close"},
        ).status_code
        == 204
    )
    recovered = candidate.get(url + "/outcome")
    assert recovered.status_code == 200 and recovered.json()["id"] == resource["id"]
    assert recovered.headers["Cache-Control"] == "no-store"
    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(DomainEvent)
                .where(DomainEvent.event_type == "ticket.created")
            )
            == 1
        )
        attachment = db.scalars(select(Attachment)).one()
        assert str(attachment.ticket_id) == resource["id"]
        assert (
            candidate.get(f"/api/v1/attachments/{attachment.id}/download").content
            == b"%PDF-1.4\nExample\n%%EOF"
        )


def test_close_expiry_and_current_asset_rights(database: Database) -> None:
    now = datetime.now(UTC)
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    client = TestClient(app, base_url=ORIGIN)
    user, headers = actor(database, client, "ADMIN")
    asset = command(
        client,
        CREATE,
        headers,
        {
            "team_id": team,
            "code": "DRAFT-ASSET",
            "serial": "fixture",
            "asset_type": "laptop",
            "state": "In Stock",
            "source_ref": "fixture",
            "source_version": 1,
        },
    )
    assert asset.status_code == 201, asset.text

    chat_id = private_chat(client, headers)

    def prepare(payload: dict[str, Any], conversation_id: str = chat_id) -> tuple[str, dict[str, Any]]:
        response = command(
            client,
            DRAFTS,
            headers,
            {"conversation_id": conversation_id, "ticket": payload},
        )
        assert response.status_code == 201, response.text
        current = response.json()
        return f"{DRAFTS}/{current['id']}", current

    ticket = ticket_payload(category)
    asset_path, asset_preview = prepare({**ticket, "asset_id": asset.json()["id"]})
    with database.transaction() as db:
        db.get_one(Account, user).role = "REQUESTER"
    assert (
        command(
            client, asset_path + "/confirm", headers, approval(asset_preview)
        ).status_code
        == 404
    )
    closed_path, closed = prepare(ticket)
    assert (
        client.delete(
            f"{CHATS}/{chat_id}", headers={**headers, "Idempotency-Key": "cancel"}
        ).status_code
        == 204
    )
    assert (
        command(client, closed_path + "/confirm", headers, approval(closed)).status_code
        == 404
    )
    expired_path, expired = prepare(ticket, private_chat(client, headers))
    now += timedelta(minutes=16)
    assert (
        command(
            client, expired_path + "/confirm", headers, approval(expired)
        ).status_code
        == 409
    )
    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == 0
