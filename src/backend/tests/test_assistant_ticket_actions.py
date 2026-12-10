from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from starlette.types import Message, Receive, Scope, Send
from test_organization import ORIGIN, SETTINGS, actor
from test_private_assistant import CHATS
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.infrastructure.models import DomainEvent
from app.main import create_app
from app.modules.assistant.storage import ChatTurn, Conversation
from app.modules.assistant.ticket_assistance import snapshot
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember
from app.modules.tickets.models import Ticket, TicketComment

ACTIONS = "/api/v1/assistant/ticket-actions"


def ticket_chat(
    client: TestClient, headers: dict[str, str], tid: UUID, audience: str
) -> str:
    response = command(
        client, CHATS, headers, {"visibility": audience, "ticket_id": str(tid)}
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def confirm_body(preview: dict[str, Any]) -> dict[str, Any]:
    return {
        "expectedVersion": preview["version"],
        "preview_digest": preview["preview_digest"],
        "confirmed": True,
    }


def test_card_actions_use_native_roles_and_state(database: Database) -> None:
    category, raw_team = prepare_catalog(database)
    team = UUID(raw_team)
    app = create_app(AuthService(database), SETTINGS)
    requester, tech, admin = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, rh = actor(database, requester, "REQUESTER")
    staff, th = actor(database, tech, "TECHNICIAN")
    _, ah = actor(database, admin, "ADMIN")
    tid = UUID(create_ticket(requester, rh, category, "Synthetic card workflow")["id"])
    with database.transaction() as db:
        db.add(TeamMember(team_id=team, account_id=staff, active=True))
        ticket = db.get_one(Ticket, tid)
        ticket.assignee_id = staff
        ticket.status = "In Progress"

    public = ticket_chat(requester, rh, tid, "PUBLIC")
    work = ticket_chat(tech, th, tid, "PUBLIC")
    private = ticket_chat(tech, th, tid, "INTERNAL")
    management = ticket_chat(admin, ah, tid, "PUBLIC")

    def prepare(client: TestClient, headers: dict[str, str], chat: str, kind: str, version: int, **fields: object) -> Response:
        return command(
            client,
            ACTIONS,
            headers,
            {
                "conversation_id": chat,
                "kind": kind,
                "ticket_version": version,
                **fields,
            },
        )

    def execute(client: TestClient, headers: dict[str, str], preview: dict[str, Any]) -> Response:
        return command(
            client, f"{ACTIONS}/{preview['id']}/confirm", headers, confirm_body(preview)
        )

    assert prepare(tech, th, work, "sql", 1, endpoint="/arbitrary").status_code == 422
    assert (
        prepare(tech, th, private, "reply", 1, text="Cross audience").status_code == 404
    )
    assert (
        prepare(
            requester, rh, public, "wait", 1, text="Pending", reason="Fixture"
        ).status_code
        == 403
    )
    wait = prepare(
        tech,
        th,
        work,
        "wait",
        1,
        text="Please confirm the cable.",
        reason="Need confirmation",
    )
    assert wait.status_code == 201, wait.text
    with database.session() as db:
        assert db.get_one(Ticket, tid).status == "In Progress"
        assert db.get_one(Ticket, tid).first_response_at is None
        assert db.scalar(select(func.count()).select_from(TicketComment)) == 0
    assert execute(tech, th, wait.json()).json()["current_status"] == "Pending"
    version = 2
    assert (
        prepare(
            tech,
            th,
            work,
            "reopen",
            version,
            reason="Attempt to resume under wrong intent",
        ).status_code
        == 409
    )
    with database.transaction() as db:
        context = snapshot(
            db,
            db.get_one(Account, staff),
            db.get_one(Conversation, UUID(private)),
            "reply_draft",
        )
        draft_id = uuid4()
        db.add(
            ChatTurn(
                id=draft_id,
                conversation_id=UUID(private),
                request_key="a" * 64,
                request_hash="b" * 64,
                question="Fixture",
                answer="Internal assistant draft",
                state="ticket_draft",
                references=[
                    [
                        "ticket_assist",
                        "reply_draft",
                        str(tid),
                        context.version,
                        context.digest,
                    ]
                ],
                citations=[],
                version=1,
                settings_version=1,
                created_at=datetime.now(UTC),
            )
        )
    assert (
        prepare(
            tech,
            th,
            work,
            "reply",
            version,
            text="Internal assistant draft",
            draft_turn_id=str(draft_id),
        ).status_code
        == 404
    )
    note = prepare(
        tech,
        th,
        private,
        "note",
        version,
        text="Private synthetic note",
        draft_turn_id=str(draft_id),
    )
    assert note.status_code == 201, note.text
    assert execute(tech, th, note.json()).json()["current_status"] == "Pending"
    response = prepare(
        requester, rh, public, "reply", version, text="Original response"
    )
    assert response.status_code == 201, response.text
    initial = response.json()
    action = f"{ACTIONS}/{initial['id']}"
    changed = requester.patch(
        action,
        headers={**rh, "Idempotency-Key": "edit-reply"},
        json={
            "expectedVersion": 1,
            "ticket_version": version,
            "text": "Edited and checked the cable.",
        },
    )
    assert changed.status_code == 200, changed.text
    assert execute(requester, rh, initial).status_code == 409
    with database.session() as db:
        assert db.get_one(Ticket, tid).status == "Pending"
        assert db.scalar(select(func.count()).select_from(TicketComment)) == 2

    async def drop_reply(scope: Scope, receive: Receive, send: Send) -> None:
        async def discard(message: Message) -> None:
            if message["type"] == "http.response.start":
                assert message["status"] == 200
                raise TimeoutError("Fixture response dropped after commit")

        await app(scope, receive, discard)

    lost = TestClient(drop_reply, base_url=ORIGIN, cookies=dict(requester.cookies))
    key = {**rh, "Idempotency-Key": "reply-once"}
    with pytest.raises(TimeoutError, match="response dropped"):
        lost.post(action + "/confirm", headers=key, json=confirm_body(changed.json()))
    saved = requester.get(action + "/outcome")
    assert saved.status_code == 200 and saved.json()["current_status"] == "In Progress"
    replay = requester.post(
        action + "/confirm", headers=key, json=confirm_body(changed.json())
    )
    assert replay.json()["effect_id"] == saved.json()["effect_id"]
    assert (
        execute(requester, rh, changed.json()).json()["effect_id"]
        == saved.json()["effect_id"]
    )
    version = saved.json()["ticket_version"]

    resolve = prepare(
        tech, th, work, "resolve", version, text="Connected successfully."
    )
    assert resolve.status_code == 201, resolve.text
    resolved = execute(tech, th, resolve.json())
    assert resolved.json()["current_status"] == "Resolved"
    version = resolved.json()["ticket_version"]
    assert prepare(admin, ah, management, "accept", version).status_code == 403
    reopen = prepare(
        requester, rh, public, "reopen", version, reason="Connection failed again"
    )
    assert reopen.status_code == 201, reopen.text
    version = execute(requester, rh, reopen.json()).json()["ticket_version"]
    again = prepare(tech, th, work, "resolve", version, text="Replaced the cable.")
    assert again.status_code == 201
    version = execute(tech, th, again.json()).json()["ticket_version"]
    accept = prepare(requester, rh, public, "accept", version)
    assert accept.status_code == 201
    assert execute(requester, rh, accept.json()).json()["current_status"] == "Closed"

    other = UUID(
        create_ticket(requester, rh, category, "Synthetic cancellation").get("id")
    )
    cancel_chat = ticket_chat(requester, rh, other, "PUBLIC")
    cancel = prepare(requester, rh, cancel_chat, "cancel", 1)
    assert cancel.status_code == 201
    assert execute(requester, rh, cancel.json()).json()["current_status"] == "Cancelled"
    assert (
        requester.delete(
            f"{CHATS}/{public}", headers={**rh, "Idempotency-Key": "close-chat"}
        ).status_code
        == 204
    )
    assert (
        requester.get(action + "/outcome").json()["effect_id"]
        == saved.json()["effect_id"]
    )
    with database.session() as db:
        replies = list(
            db.scalars(select(TicketComment).where(TicketComment.ticket_id == tid))
        )
        assert (
            sum(row.content == "Edited and checked the cable." for row in replies) == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(DomainEvent)
                .where(
                    DomainEvent.aggregate_id == tid,
                    DomainEvent.event_type == "ticket.resumed",
                )
            )
            == 1
        )


def test_card_confirmation_revoked_or_expired_has_no_effect(database: Database) -> None:
    now = datetime.now(UTC)
    category, raw_team = prepare_catalog(database)
    team = UUID(raw_team)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    owner, tech = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    _, rh = actor(database, owner, "REQUESTER")
    staff, th = actor(database, tech, "TECHNICIAN")
    tid = UUID(create_ticket(owner, rh, category, "Synthetic stale confirmation")["id"])
    with database.transaction() as db:
        db.add(TeamMember(team_id=team, account_id=staff, active=True))
    own = ticket_chat(owner, rh, tid, "PUBLIC")
    internal = ticket_chat(tech, th, tid, "INTERNAL")
    reply = command(
        owner,
        ACTIONS,
        rh,
        {
            "conversation_id": own,
            "kind": "reply",
            "ticket_version": 1,
            "text": "Expired reply",
        },
    )
    note = command(
        tech,
        ACTIONS,
        th,
        {
            "conversation_id": internal,
            "kind": "note",
            "ticket_version": 1,
            "text": "Private note",
        },
    )
    assert reply.status_code == note.status_code == 201
    with database.transaction() as db:
        db.get_one(TeamMember, (team, staff)).active = False
    assert (
        command(
            tech,
            f"{ACTIONS}/{note.json()['id']}/confirm",
            th,
            confirm_body(note.json()),
        ).status_code
        == 404
    )
    with database.transaction() as db:
        db.get_one(Ticket, tid).version += 1
    url = f"{ACTIONS}/{reply.json()['id']}"
    assert (
        command(owner, url + "/confirm", rh, confirm_body(reply.json())).status_code
        == 409
    )
    refreshed = owner.patch(
        url,
        headers={**rh, "Idempotency-Key": "refresh-stale"},
        json={"expectedVersion": 1, "ticket_version": 2, "text": "Expired reply"},
    )
    assert refreshed.status_code == 200 and refreshed.json()["text"] == "Expired reply"
    now += timedelta(minutes=16)
    assert (
        command(
            owner,
            f"{ACTIONS}/{reply.json()['id']}/confirm",
            rh,
            confirm_body(refreshed.json()),
        ).status_code
        == 409
    )
    abandoned = owner.patch(
        url,
        headers={**rh, "Idempotency-Key": "refresh-but-close"},
        json={
            "expectedVersion": 2,
            "ticket_version": 2,
            "text": "Unconfirmed after close",
        },
    )
    assert abandoned.status_code == 200, abandoned.text
    assert (
        owner.delete(
            f"{CHATS}/{own}", headers={**rh, "Idempotency-Key": "close-stale-chat"}
        ).status_code
        == 204
    )
    assert (
        command(owner, url + "/confirm", rh, confirm_body(abandoned.json())).status_code
        == 404
    )
    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(TicketComment)) == 0
        assert db.get_one(Ticket, tid).status == "New"
