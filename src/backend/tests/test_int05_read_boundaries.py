from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.knowledge.sources import KnowledgeGrant


def test_availability_and_management_discovery_do_not_grant_content(database: Database) -> None:
    app = create_app(AuthService(database), SETTINGS)
    admin, manager, requester = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    admin_id, _ = actor(database, admin, "ADMIN")
    manager_id, manager_headers = actor(database, manager, "IT_MANAGER")
    _, requester_headers = actor(database, requester, "REQUESTER")
    availability = requester.get("/api/v1/assistant/availability")
    assert availability.status_code == 200
    assert availability.json() == {"enabled": False, "available": False}
    assert requester.get("/api/v1/admin/assistant").status_code == 403
    path = "/api/v1/knowledge/editorial"
    assert requester.get(path).status_code == 403
    assert admin.get(path).json()["total"] == 0
    collection = uuid4()
    grant_id = uuid4()
    with database.transaction() as db:
        db.add(KnowledgeGrant(id=grant_id, collection_id=collection, grantee_id=manager_id, granted_by=admin_id, capability="author", version=1, expires_at=datetime.now(UTC)+timedelta(hours=1)))
    assert manager.get(path).json()["collections"] == [str(collection)]
    created = command(manager, "/api/v1/knowledge", manager_headers, {"collection_id": str(collection), "title": "Private discovery draft"})
    assert created.status_code == 201
    assert admin.get(path).json()["total"] == 0
    own = manager.get(path + "?page_size=1").json()
    assert own["total"] == 1 and own["items"][0]["capabilities"] == ["author"]
    assert manager.get("/api/v1/knowledge").json()["total"] == 0
    chat = command(requester,"/api/v1/assistant/conversations",requester_headers,{"visibility":"PUBLIC"})
    assert chat.status_code == 201
    assert admin.get("/api/v1/assistant/conversations/"+chat.json()["id"]).status_code == 404
    with database.transaction() as db:
        db.get_one(KnowledgeGrant,grant_id).revoked_at=datetime.now(UTC)
    assert manager.get(path).json()["total"] == 0
    with database.transaction() as db:
        db.get_one(KnowledgeGrant,grant_id).revoked_at=None
        db.get_one(Account,admin_id).active=False
    assert manager.get(path).json()["collections"] == []
    assert manager.get(path).json()["total"] == 0
    assert UUID(created.json()["id"])
