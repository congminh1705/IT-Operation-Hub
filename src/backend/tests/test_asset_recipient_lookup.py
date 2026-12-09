from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService


def test_asset_recipients_are_minimal_active_management_lookup(database: Database) -> None:
    app = create_app(AuthService(database), SETTINGS)
    clients = [TestClient(app, base_url=ORIGIN) for _ in range(4)]
    ids = [
        actor(database, client, role)[0]
        for client, role in zip(
            clients, ("ADMIN", "IT_MANAGER", "TECHNICIAN", "REQUESTER"), strict=True
        )
    ]
    path = "/api/v1/lookups?kind=asset_recipients"
    for client in clients[:2]:
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["total"] == 4
        assert {item["id"] for item in response.json()["items"]} == {
            str(value) for value in ids
        }
        assert all(
            set(item) == {"id", "name", "active", "version"}
            for item in response.json()["items"]
        )
        assert len(client.get(path + "&page_size=1").json()["items"]) == 1
    assert clients[1].get("/api/v1/users").status_code == 403
    assert clients[2].get(path).status_code == 403
    assert clients[3].get(path).status_code == 403
    with database.transaction() as db:
        db.get_one(Account, ids[3]).active = False
    assert clients[0].get(path).json()["total"] == 3
