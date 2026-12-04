from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_private_assistant import CHATS
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.infrastructure.events import Actor, Target, enqueue_event
from app.infrastructure.models import OutboxDelivery
from app.main import create_app
from app.modules.auth.service import AuthService

WORKSPACE = "/api/v1/assistant/workspace"


@pytest.fixture
def workspace_fixture(database: Database):
    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, requester, outsider, tech, manager = (
        TestClient(app, base_url=ORIGIN) for _ in range(5)
    )
    admin_id, ah = actor(database, admin, "ADMIN")
    _, rh = actor(database, requester, "REQUESTER")
    actor(database, outsider, "REQUESTER")
    actor(database, tech, "TECHNICIAN")
    actor(database, manager, "IT_MANAGER")
    ticket = create_ticket(requester, rh, category, "Workspace public fixture")
    return admin, requester, outsider, tech, manager, admin_id, ah, ticket


def test_workspace_polling_is_scoped_and_independent_of_chat(
    database: Database, workspace_fixture
) -> None:
    admin, requester, outsider, tech, manager, admin_id, ah, ticket = workspace_fixture
    url = WORKSPACE + "/activity"
    empty = admin.get(url)
    assert empty.status_code == 200, empty.text
    assert empty.json()["runs"]["items"] == []
    assert empty.json()["approvals"]["items"] == []
    assert empty.headers["cache-control"] == "no-store"
    chat = command(admin, CHATS, ah, {"visibility": "PUBLIC"})
    assert chat.status_code == 201, chat.text
    tid = UUID(ticket["id"])
    with database.transaction() as db:
        event_id = enqueue_event(
            db,
            actor=Actor("user", admin_id),
            target=Target("ticket", tid),
            event_type="ticket.priority_changed",
            schema_version=1,
            aggregate_version=ticket["version"],
            handlers=("automation.affected_work",),
            correlation_id=uuid4(),
        )
        db.flush()
        run = db.scalars(
            select(OutboxDelivery).where(OutboxDelivery.event_id == event_id)
        ).one()
        run_id = run.id

    assert (
        admin.delete(
            f"{CHATS}/{chat.json()['id']}",
            headers={**ah, "Idempotency-Key": "close-workspace-chat"},
        ).status_code
        == 204
    )
    response = admin.get(url).json()
    assert response["approvals"]["total"] == 0
    item = next(item for item in response["runs"]["items"] if item["id"] == str(run_id))
    assert item["status"] == "Queued"
    with database.transaction() as db:
        db.get_one(OutboxDelivery, run_id).delivered_at = datetime.now(UTC)
    current = admin.get(url).json()
    item = next(item for item in current["runs"]["items"] if item["id"] == str(run_id))
    assert item["status"] == "Processed"

    public = requester.get(url, params={"ticket_id": str(tid)})
    assert public.status_code == 200, public.text
    assert public.json() == {
        "scope": "REQUESTER",
        "ticket": {
            "id": str(tid),
            "status": ticket["status"],
            "version": ticket["version"],
        },
    }
    assert requester.get(url).json() == {"scope": "REQUESTER", "ticket": None}
    assert outsider.get(url, params={"ticket_id": str(tid)}).status_code == 404
    assert set(tech.get(url).json()) == {"scope", "tasks"}
    assert manager.get(url).json()["runs"]["total"] == 0
