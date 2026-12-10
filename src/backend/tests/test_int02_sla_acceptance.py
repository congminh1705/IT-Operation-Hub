from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.models import AuthSession
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember
from app.modules.sla.scanner import SLAIntent, scan_sla
from app.modules.tickets.models import Ticket


def test_tc_sla01_03_first_response_pending_and_closed_time(database: Database) -> None:
    category, team = prepare_catalog(database)
    started = datetime.now(UTC).replace(hour=8, minute=0, second=0, microsecond=0)
    now = started
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    owner, manager = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    _, owner_headers = actor(database, owner, "REQUESTER")
    manager_id, manager_headers = actor(database, manager, "IT_MANAGER")
    with database.transaction() as db:
        db.execute(
            update(AuthSession).values(
                idle_until=started + timedelta(days=1),
                expires_at=started + timedelta(days=1),
            )
        )
        db.add(TeamMember(team_id=UUID(team), account_id=manager_id, active=True))
    created = command(owner, "/api/v1/tickets", owner_headers, ticket_payload(category))
    assert created.status_code == 201, created.text
    ticket = created.json()
    assert ticket["priority"] == "P2"
    path = f"/api/v1/tickets/{ticket['id']}"

    def move(target: str, **fields: str) -> dict[str, Any]:
        client, headers = (
            (owner, owner_headers) if target == "Closed" else (manager, manager_headers)
        )
        current = client.get(path).json()
        result = command(
            client,
            path + "/transitions",
            headers,
            {
                "expectedVersion": current["version"],
                "target_status": target,
                **fields,
            },
        )
        assert result.status_code == 200, result.text
        payload = result.json()
        assert isinstance(payload, dict)
        return payload

    now = started + timedelta(minutes=5)
    assigned = command(
        manager,
        path + "/assignment",
        manager_headers,
        {
            "expectedVersion": 1,
            "team_id": team,
            "assignee_id": str(manager_id),
            "reason": "Synthetic SLA assignment",
        },
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["sla"]["first_response_at"] is None
    move("Open")
    move("In Progress")
    now = started + timedelta(minutes=10)
    assert (
        command(
            manager,
            path + "/comments",
            manager_headers,
            {
                "visibility": "INTERNAL",
                "content": "Synthetic note",
            },
        ).status_code
        == 201
    )
    assert owner.get(path).json()["sla"]["first_response_at"] is None
    now = started + timedelta(minutes=20)
    assert (
        command(
            manager,
            path + "/comments",
            manager_headers,
            {
                "visibility": "PUBLIC",
                "content": "Synthetic reply",
            },
        ).status_code
        == 201
    )
    sla = owner.get(path).json()["sla"]
    assert sla["response_used_seconds"] == 20 * 60  # TC-SLA01
    assert datetime.fromisoformat(sla["first_response_at"]) == now

    now = started + timedelta(hours=1)
    assert (
        move(
            "Pending",
            reason="Waiting for information",
            public_message="Please confirm details",
        )["sla"]["resolution"]["label"]
        == "paused"
    )
    now = started + timedelta(hours=3)
    assert (
        command(
            owner,
            path + "/comments",
            owner_headers,
            {
                "visibility": "PUBLIC",
                "content": "Confirmed",
            },
        ).status_code
        == 201
    )
    now = started + timedelta(hours=4)
    assert (
        move("Resolved", public_message="Restored")["sla"]["resolution_used_seconds"]
        == 7200
    )  # TC-SLA02

    now = started + timedelta(hours=5)
    move("Closed")
    now = started + timedelta(hours=7)
    assert (
        move("In Progress", reason="Issue returned")["sla"]["resolution"][
            "elapsed_seconds"
        ]
        == 7200
    )
    now = started + timedelta(hours=8)
    assert (
        move("Resolved", public_message="Restored again")["sla"][
            "resolution_used_seconds"
        ]
        == 10800
    )  # TC-SLA03


def test_tc_sla06_10_resolution_thresholds_and_paused_fixture(
    database: Database,
) -> None:
    category, _ = prepare_catalog(database)
    started = datetime.now(UTC)
    now = started
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    owner, manager = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    _, owner_headers = actor(database, owner, "REQUESTER")
    manager_id, _ = actor(database, manager, "IT_MANAGER")
    with database.transaction() as db:
        db.execute(
            update(AuthSession).values(
                idle_until=started + timedelta(days=1),
                expires_at=started + timedelta(days=1),
            )
        )
    created = command(owner, "/api/v1/tickets", owner_headers, ticket_payload(category))
    assert created.status_code == 201, created.text
    ticket_id = UUID(created.json()["id"])
    path = f"/api/v1/tickets/{ticket_id}"
    assert created.json()["sla"]["resolution"]["budget_seconds"] == 8 * 3600
    for elapsed, expected in [
        (timedelta(hours=6, minutes=24), "at_risk"),
        (timedelta(hours=8), "breached"),
    ]:
        now = started + elapsed
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(
                pool.map(
                    lambda _, instant=now: scan_sla(database, lambda: instant), range(2)
                )
            )
        assert owner.get(path).json()["sla"]["resolution"]["label"] == expected
    with database.transaction() as db:
        intents = db.scalars(
            select(SLAIntent)
            .where(
                SLAIntent.ticket_id == ticket_id, SLAIntent.clock_type == "resolution"
            )
            .order_by(SLAIntent.threshold)
        ).all()
        assert [(row.threshold, row.recipient_id) for row in intents] == [
            (80, manager_id),
            (100, manager_id),
        ]
        ticket = db.get_one(Ticket, ticket_id)
        ticket.status = "Pending"
        ticket.assignee_id = manager_id
        ticket.resolution_paused = True
        ticket.resolution_used_seconds = 8 * 3600
    now = started + timedelta(hours=9)
    sla = owner.get(path).json()["sla"]  # TC-SLA10 engine-only fixture.
    assert sla["first_response_at"] is None
    assert sla["response"]["elapsed_seconds"] == 9 * 3600
    assert sla["resolution"]["label"] == "paused"
    assert sla["resolution"]["elapsed_seconds"] == 8 * 3600
