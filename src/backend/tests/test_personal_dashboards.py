from datetime import UTC, datetime
from uuid import UUID

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_planning_inventory import CREATE
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.tickets.models import Ticket

DASHBOARDS = "/api/v1/dashboards"


def test_requester_waiting_and_repair_asset_populations(database: Database) -> None:
    category, team = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    admin, requester, outsider, technician = (
        TestClient(app, base_url=ORIGIN) for _ in range(4)
    )
    _, ah = actor(database, admin, "ADMIN")
    holder, rh = actor(database, requester, "REQUESTER")
    _, oh = actor(database, outsider, "REQUESTER")
    technician_id, _ = actor(database, technician, "TECHNICIAN")
    url = DASHBOARDS + "/requester"
    assert TestClient(app, base_url=ORIGIN).get(url).status_code == 401
    assert admin.get(url).status_code == technician.get(url).status_code == 403
    assert requester.get(url, params={"asset_page": 0}).status_code == 422
    assert requester.get(url).json()["waiting_requests"]["total"] == 0

    pending, resolved, closed = [
        create_ticket(requester, rh, category, state)
        for state in ("Pending fixture", "Resolved fixture", "Closed fixture")
    ]
    foreign = create_ticket(outsider, oh, category, "Foreign fixture")
    with database.transaction() as db:
        for ticket, status in (
            (pending, "Pending"),
            (resolved, "Resolved"),
            (closed, "Closed"),
            (foreign, "Pending"),
        ):
            row = db.get_one(Ticket, UUID(ticket["id"]))
            row.status = status
            row.assignee_id = technician_id

    asset = command(
        admin,
        CREATE,
        ah,
        {
            "team_id": team,
            "code": "PERSONAL-REPAIR-FIXTURE",
            "asset_type": "LAPTOP",
            "state": "In Stock",
            "source_ref": "fixture",
            "source_version": 1,
        },
    )
    assert asset.status_code == 201, asset.text
    asset_id = asset.json()["id"]
    native_asset = f"/api/v1/assets/{asset_id}"
    issued = command(
        admin,
        native_asset + "/assignments",
        ah,
        {
            "expected_version": 1,
            "user_id": str(holder),
            "notes": "Fixture",
        },
    )
    assert issued.status_code == 200, issued.text
    repair = command(
        admin,
        native_asset + "/transitions",
        ah,
        {
            "expected_version": 2,
            "state": "Under Repair",
            "reason": "Fixture repair reason",
        },
    )
    assert repair.status_code == 200, repair.text

    results = [
        requester.get(url, params={"request_page": page, "page_size": 1})
        for page in (1, 2, 3)
    ]
    assert all(item.status_code == 200 for item in results)
    assert all(item.headers["cache-control"] == "no-store" for item in results)
    dashboards = [item.json() for item in results]
    assert all(
        set(item) == {"as_of", "waiting_requests", "assigned_assets"}
        for item in dashboards
    )
    assert all(datetime.fromisoformat(item["as_of"]) == now for item in dashboards)
    pages = [item["waiting_requests"] for item in dashboards]
    assert [page["total"] for page in pages] == [2, 2, 2]
    assert not pages[2]["items"]
    assert {
        row["id"]: row["next_actions"] for page in pages for row in page["items"]
    } == {pending["id"]: ["REPLY"], resolved["id"]: ["ACCEPT", "REOPEN"]}
    assets = dashboards[0]["assigned_assets"]
    assert assets["total"] == 1
    assert assets["items"] == [
        {
            "id": asset_id,
            "code": asset.json()["code"],
            "asset_type": asset.json()["asset_type"],
            "state": "Under Repair",
        }
    ]
    assert outsider.get(url).json()["assigned_assets"]["total"] == 0
    returned = command(
        admin,
        native_asset + "/returns",
        ah,
        {
            "expected_version": 3,
            "state": "Under Repair",
        },
    )
    assert returned.status_code == 200, returned.text
    assert requester.get(url).json()["assigned_assets"]["total"] == 0
