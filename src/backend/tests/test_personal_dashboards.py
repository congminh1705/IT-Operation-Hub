from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from test_manual_work import manual_input
from test_organization import ORIGIN, SETTINGS, actor
from test_planning_inventory import CREATE
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.organization.models import Team, TeamMember
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import PlanCarryover, PlanVersion, WorkTask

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


def test_technician_multi_team_populations_and_current_sla(database: Database) -> None:
    category, intake = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    tech, owner, admin = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    tech_id, th = actor(database, tech, "TECHNICIAN")
    _, oh = actor(database, owner, "REQUESTER")
    admin_id, ah = actor(database, admin, "ADMIN")
    url = DASHBOARDS + "/technician"
    assert owner.get(url).status_code == admin.get(url).status_code == 403
    assert tech.get(url).json()["unclaimed_tickets"]["total"] == 0

    tickets = {
        key: create_ticket(owner, oh, category, f"Technician dashboard {key}")
        for key in ("assigned", "queue_first", "queue_second", "resolved")
    }
    tickets["own_outside"] = create_ticket(
        tech, th, category, "Own ticket in outside team"
    )
    second, outside = uuid4(), uuid4()
    with database.transaction() as db:
        for identifier, name in ((second, "Second"), (outside, "Outside")):
            db.add(
                Team(
                    id=identifier,
                    name=name,
                    name_key=name.lower(),
                    active=True,
                    intake=False,
                    version=1,
                )
            )
        db.flush()
        for team_id in (UUID(intake), second):
            db.add(TeamMember(team_id=team_id, account_id=tech_id, active=True))
        for key, dto in tickets.items():
            row = db.get_one(Ticket, UUID(dto["id"]))
            row.first_response_at = now
            # Historical response pressure no longer contributes to the current metric.
            row.response_used_seconds = (
                row.sla_snapshot[row.priority]["response_seconds"] + 1
            )
            if key == "assigned":
                row.assignee_id = tech_id
                row.status = "Pending"
                row.resolution_paused = True
                row.resolution_used_seconds = (
                    row.sla_snapshot[row.priority]["resolution_seconds"] + 1
                )
            elif key == "queue_second":
                row.team_id = second
                row.resolution_used_seconds = (
                    row.sla_snapshot[row.priority]["resolution_seconds"] * 9 // 10
                )
            elif key == "own_outside":
                row.team_id = outside
                row.assignee_id = tech_id
            elif key == "resolved":
                row.status = "Resolved"
                row.assignee_id = tech_id

    selected = tickets["queue_second"]["id"]
    body = manual_input("")
    body["tasks"][0]["required_skill_ids"] = []
    created = command(admin, f"/api/v1/tickets/{selected}/plans", ah, body)
    assert created.status_code == 201, created.text
    plan = created.json()
    task_id = UUID(plan["tasks"][0]["id"])
    effective_id = uuid4()
    with database.transaction() as db:
        old = db.get_one(PlanVersion, UUID(plan["plan_version_id"]))
        old.state = "Superseded"
        db.add(
            PlanVersion(
                id=effective_id,
                plan_id=old.plan_id,
                ticket_id=old.ticket_id,
                version=2,
                state="Effective",
                goal=old.goal,
                source_ticket_version=old.source_ticket_version,
            )
        )
        db.flush()
        db.get_one(WorkTask, task_id).assignee_id = tech_id
        db.add(
            PlanCarryover(
                plan_version_id=effective_id,
                task_id=task_id,
                reviewed_task_version=1,
                reviewed_by=admin_id,
            )
        )

    def read(**params: str | int) -> dict[str, Any]:
        response = tech.get(url, params=params)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        payload = response.json()
        assert isinstance(payload, dict)
        return payload

    def ids(section: dict[str, Any]) -> set[str]:
        return {entry["id"] for entry in section["items"]}

    result = read(page_size=1)
    other_page = read(page_size=1, unclaimed_page=2)
    beyond = read(page_size=1, unclaimed_page=3)
    assert [
        item["unclaimed_tickets"]["total"] for item in (result, other_page, beyond)
    ] == [2, 2, 2]
    assert ids(result["unclaimed_tickets"]) | ids(other_page["unclaimed_tickets"]) == {
        tickets["queue_first"]["id"],
        selected,
    }
    assert not ids(beyond["unclaimed_tickets"])
    for section in (
        "assigned_tickets",
        "assigned_tasks",
        "sla_breached",
        "sla_at_risk",
    ):
        assert result[section] == other_page[section] == beyond[section]
    assert ids(result["assigned_tickets"]) == {tickets["assigned"]["id"]}
    assert ids(result["sla_breached"]) == {tickets["assigned"]["id"]}
    assert ids(result["sla_at_risk"]) == {selected}
    assert ids(result["assigned_tasks"]) == {str(task_id)}

    with database.transaction() as db:
        db.get_one(TeamMember, (second, tech_id)).active = False
    after = read()
    assert ids(after["unclaimed_tickets"]) == {tickets["queue_first"]["id"]}
    assert after["sla_at_risk"]["total"] == after["assigned_tasks"]["total"] == 0
    assert ids(after["assigned_tickets"]) == {tickets["assigned"]["id"]}
