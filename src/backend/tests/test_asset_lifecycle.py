from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_planning_inventory import CREATE
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService


def test_asset_lifecycle_and_ticket_gate(database: Database) -> None:
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, holder, outsider = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, headers = actor(database, admin, "ADMIN")
    holder_id, holder_headers = actor(database, holder, "REQUESTER")
    _, outsider_headers = actor(database, outsider, "REQUESTER")
    created = command(
        admin,
        CREATE,
        headers,
        {
            "team_id": team,
            "code": "asset-02",
            "asset_type": "laptop",
            "state": "In Stock",
            "source_ref": "demo",
            "source_version": 1,
        },
    )
    assert created.status_code == 201, created.text
    asset_id = created.json()["id"]
    url = f"/api/v1/assets/{asset_id}"
    issue = {"expected_version": 1, "user_id": str(holder_id), "notes": "DEMO"}
    assert (
        command(
            admin, f"{url}/assignments", headers, {**issue, "user_id": str(uuid4())}
        ).status_code
        == 422
    )
    assert (
        command(holder, f"{url}/assignments", holder_headers, issue).status_code == 403
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(
            pool.map(
                lambda _: command(admin, f"{url}/assignments", headers, issue), range(2)
            )
        )
    assert sorted(response.status_code for response in outcomes) == [200, 409]
    assert admin.get(url).json()["asset"]["state"] == "In Use"
    payload = {**ticket_payload(category), "asset_id": asset_id}
    picker = "/api/v1/assets/ticket-picker"
    assert holder.get(picker).json()["total"] == 1
    assert outsider.get(picker).json()["total"] == 0
    assert (
        command(outsider, "/api/v1/tickets", outsider_headers, payload).status_code
        == 404
    )
    ticket = command(holder, "/api/v1/tickets", holder_headers, payload)
    assert ticket.status_code == 201, ticket.text
    assert holder.get(f"{url}/tickets").json()["total"] == 1

    repair = command(
        admin,
        f"{url}/transitions",
        headers,
        {"expected_version": 2, "state": "Under Repair", "reason": "DEMO repair"},
    )
    assert repair.status_code == 200, repair.text
    assert repair.json()["current_assignment"]["holder_id"] == str(holder_id)
    assert (
        command(
            admin,
            f"{url}/transitions",
            headers,
            {"expected_version": 3, "state": "Retired", "reason": "DEMO retirement"},
        ).status_code
        == 409
    )

    def transition(version: int, state: str, status: int, reason: str = "DEMO") -> None:
        response = command(
            admin,
            f"{url}/transitions",
            headers,
            {"expected_version": version, "state": state, "reason": reason},
        )
        assert response.status_code == status, response.text

    transition(3, "In Use", 200)
    transition(4, "In Stock", 409)
    transition(4, "Under Repair", 422, "  ")
    returned_payload = {"expected_version": 4, "state": "Under Repair"}
    replay_headers = {**headers, "Idempotency-Key": str(uuid4())}
    returned = admin.post(
        f"{url}/returns", json=returned_payload, headers=replay_headers
    )
    assert returned.status_code == 200, returned.text
    replay = admin.post(f"{url}/returns", json=returned_payload, headers=replay_headers)
    assert replay.json() == returned.json()
    assert returned.json()["current_assignment"] is None
    assert returned.json()["assignment_history"][0]["returned_at"] is not None
    assert holder.get(picker).json()["total"] == 0
    assert (
        command(holder, "/api/v1/tickets", holder_headers, payload).status_code == 404
    )
    transition(5, "In Use", 409)
    transition(5, "In Stock", 200)
    transition(6, "In Use", 409)
    transition(6, "Under Repair", 200)
    transition(7, "Retired", 200)
    transition(8, "In Stock", 409)
