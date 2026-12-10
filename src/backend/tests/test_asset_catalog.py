from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from httpx2 import Response
from test_organization import ORIGIN, SETTINGS, actor
from test_planning_inventory import CREATE
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.assets.catalog import AssetAssignment, AssetTicketLink
from app.modules.auth.service import AuthService
from app.modules.organization.models import Team, TeamMember
from app.modules.tickets.models import Ticket

ASSETS = "/api/v1/assets"


def test_asset_metadata_and_scoped_catalog(database: Database) -> None:
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, holder, outsider, technician = [
        TestClient(app, base_url=ORIGIN) for _ in range(4)
    ]
    _, admin_headers = actor(database, admin, "ADMIN")
    holder_id, holder_headers = actor(database, holder, "REQUESTER")
    outsider_id, outsider_headers = actor(database, outsider, "REQUESTER")
    technician_id, _ = actor(database, technician, "TECHNICIAN")
    body = {
        "team_id": team,
        "code": "repair-1",
        "serial": "secret-1",
        "asset_type": "laptop",
        "state": "Under Repair",
        "source_ref": "demo",
        "source_version": 1,
    }
    first = command(admin, CREATE, admin_headers, body)
    assert first.status_code == 201, first.text
    asset_id = UUID(first.json()["id"])
    second = command(
        admin, CREATE, admin_headers, {**body, "code": "repair-2", "serial": "secret-2"}
    )
    assert second.status_code == 201
    other_tid = uuid4()
    response = command(
        holder, "/api/v1/tickets", holder_headers, ticket_payload(category)
    )
    assert response.status_code == 201, response.text
    ticket_id = UUID(response.json()["id"])
    other_ticket = command(
        outsider, "/api/v1/tickets", outsider_headers, ticket_payload(category)
    )
    assert other_ticket.status_code == 201, other_ticket.text
    other_ticket_id = UUID(other_ticket.json()["id"])
    now = datetime.now(UTC)
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=technician_id, active=True))
        db.add(
            Team(
                id=other_tid,
                name="Other",
                name_key="other",
                active=True,
                intake=False,
                version=1,
            )
        )
        db.add_all(
            [
                AssetAssignment(
                    id=uuid4(),
                    asset_id=asset_id,
                    holder_id=outsider_id,
                    assigned_at=now - timedelta(days=3),
                    returned_at=now - timedelta(days=2),
                ),
                AssetAssignment(
                    id=uuid4(), asset_id=asset_id, holder_id=holder_id, assigned_at=now
                ),
                AssetTicketLink(asset_id=asset_id, ticket_id=ticket_id),
                AssetTicketLink(asset_id=asset_id, ticket_id=other_ticket_id),
            ]
        )
    url = f"{ASSETS}/{asset_id}"
    assert (
        holder.get(ASSETS, params={"scope": "own", "q": "repair"}).json()["total"] == 1
    )
    assert holder.get(ASSETS, params={"q": "secret-1"}).json()["total"] == 0
    assert holder.get(ASSETS, params={"state": "In Stock"}).json()["total"] == 0
    assert admin.get(ASSETS, params={"state": "Under Repair"}).json()["total"] == 2
    assert holder.get(ASSETS, params={"state": "forged"}).status_code == 422
    assert outsider.get(ASSETS).json()["total"] == 0
    assert outsider.get(url).status_code == 404
    assert holder.get(f"{ASSETS}/{second.json()['id']}").status_code == 404
    own = holder.get(url).json()
    assert own["asset"]["state"] == "Under Repair"
    assert "serial" not in own["asset"]
    assert own["current_assignment"]["holder_id"] == str(holder_id)
    assert len(own["assignment_history"]) == 1
    assert own["assignment_history"][0]["holder_name"]
    assert technician.get(ASSETS, params={"scope": "support"}).json()["total"] == 1
    support = technician.get(url).json()
    assert len(support["assignment_history"]) == 2
    assert set(support["related_ticket_ids"]) == {str(ticket_id), str(other_ticket_id)}
    history = technician.get(f"{url}/assignments", params={"page_size": 1}).json()
    assert history["total"] == 2 and len(history["items"]) == 1
    assert holder.get(f"{url}/assignments").json()["total"] == 1
    assert technician.get(f"{url}/tickets").json()["total"] == 2
    assert holder.get(f"{url}/tickets").json()["total"] == 1
    with database.transaction() as db:
        db.get_one(Ticket, ticket_id).team_id = other_tid
    assert technician.get(f"{url}/tickets").json()["total"] == 1
    assert technician.get(url).json()["related_ticket_ids"] == [str(other_ticket_id)]
    with database.transaction() as db:
        db.get_one(Ticket, other_ticket_id).team_id = other_tid
    assert technician.get(url).status_code == 404
    assert holder.get(url).json()["related_ticket_ids"] == [str(ticket_id)]
    assert technician.get(f"{url}/tickets").status_code == 404
    spec = app.openapi()
    assert spec["paths"][f"{ASSETS}/{{asset_id}}/tickets"]["get"]["operationId"] == (
        "listAssetTickets"
    )

    def patch(client: TestClient, headers: dict[str, str], **fields: object) -> Response:
        return client.patch(
            url,
            json={"expected_version": 1, **fields},
            headers={**headers, "Idempotency-Key": str(uuid4())},
        )

    assert patch(holder, holder_headers, code="denied").status_code == 403
    assert patch(admin, admin_headers, holder_id=str(outsider_id)).status_code == 422
    assert patch(admin, admin_headers, serial="secret-2").status_code == 409
    assert patch(admin, admin_headers, code="repair-2").status_code == 409
    assert (
        patch(
            admin,
            admin_headers,
            purchase_date="2026-12-01",
            warranty_expiry="2026-11-01",
        ).status_code
        == 422
    )
    updated = patch(
        admin,
        admin_headers,
        serial=None,
        purchase_date="2026-12-01",
        warranty_expiry="2027-12-01",
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["asset"]["version"] == 2
    assert updated.json()["asset"]["serial"] is None
    assert updated.json()["current_assignment"]["holder_id"] == str(holder_id)
    assert patch(admin, admin_headers, code="stale").status_code == 409
