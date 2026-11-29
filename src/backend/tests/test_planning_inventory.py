from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.assets.inventory import planning_assets
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember
from app.modules.tickets.assignment import TicketCommandRejected

CREATE = "/api/v1/assets/planning-inventory"


def test_inventory_persists_unique_scoped_demo_sources(database: Database) -> None:
    _, team = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    manager, requester = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    manager_id, headers = actor(database, manager, "IT_MANAGER")
    requester_id, denied = actor(database, requester, "REQUESTER")
    body = {
        "team_id": team,
        "code": "demo-01",
        "serial": "lab-01",
        "asset_type": "laptop",
        "state": "In Stock",
        "source_ref": "demo-inventory",
        "source_version": 2,
    }
    assert command(manager, CREATE, headers, body).status_code == 403
    assert command(requester, CREATE, denied, body).status_code == 403
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=manager_id, active=True))
    created = command(manager, CREATE, headers, body)
    assert created.status_code == 201, created.text
    assert created.json()["source_version"] == 2
    assert (
        command(
            manager, CREATE, headers, {**body, "code": "DEMO-01", "serial": "other"}
        ).status_code
        == 409
    )
    assert (
        command(
            manager, CREATE, headers, {**body, "code": "other", "serial": "LAB-01"}
        ).status_code
        == 409
    )
    assert (
        command(manager, CREATE, headers, {**body, "state": "In Use"}).status_code
        == 422
    )
    with database.session() as db:
        manager_account = db.get_one(Account, manager_id)
        assert len(planning_assets(db, manager_account, UUID(team), "LAPTOP")) == 1
        assert planning_assets(db, manager_account, UUID(team), "MONITOR") == ()
        with pytest.raises(TicketCommandRejected, match="INVENTORY_SCOPE_DENIED"):
            planning_assets(db, db.get_one(Account, requester_id), UUID(team), "LAPTOP")


def test_inventory_preview_reports_shortage_and_rejects_holds(
    database: Database,
) -> None:
    from sqlalchemy import select

    from app.modules.assets.inventory import InventoryAsset

    _, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    manager, requester = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    manager_id, headers = actor(database, manager, "IT_MANAGER")
    actor(database, requester, "REQUESTER")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=manager_id, active=True))
    endpoint = "/api/v1/assets/availability-preview"
    request = {"team_id": team, "asset_type": "laptop", "requested_quantity": 2}
    unknown = manager.post(endpoint, json=request).json()
    assert unknown["status"] == "Unknown"
    assert (
        unknown["available_quantity"] is None and unknown["shortage_quantity"] is None
    )
    assert requester.post(endpoint, json=request).status_code == 403

    setup = {
        "team_id": team,
        "code": "demo-1",
        "serial": "secret-serial",
        "asset_type": "laptop",
        "state": "In Stock",
        "source_ref": "demo-register",
        "source_version": 1,
    }
    assert command(manager, CREATE, headers, setup).status_code == 201
    assert (
        command(
            manager,
            CREATE,
            headers,
            {**setup, "code": "demo-2", "serial": "lab-2", "state": "Under Repair"},
        ).status_code
        == 201
    )
    first = manager.post(endpoint, json=request).json()
    second = manager.post(endpoint, json=request).json()
    assert first["status"] == second["status"] == "Shortage"
    assert first["available_quantity"] == 1 and first["shortage_quantity"] == 1
    assert first["source_snapshot"] == second["source_snapshot"]
    assert first["clarification_required"] is True
    assert "SECRET-SERIAL" not in str(first) and "DEMO-REGISTER" not in str(first)
    for _ in range(2):
        rejected = manager.post(endpoint, json={**request, "mode": "RESERVE"})
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "INVENTORY_RESERVATION_UNSUPPORTED"
    with database.session() as db:
        assert sorted(db.scalars(select(InventoryAsset.state))) == [
            "In Stock",
            "Under Repair",
        ]

    assert (
        command(
            manager, CREATE, headers, {**setup, "code": "demo-3", "serial": "lab-3"}
        ).status_code
        == 201
    )
    stale = manager.post(
        endpoint, json={**request, "expected_snapshot": first["source_snapshot"]}
    ).json()
    assert stale["status"] == "Stale" and stale["clarification_required"] is True
    current = manager.post(endpoint, json=request).json()
    assert current["status"] == "Available" and current["available_quantity"] == 2
    with database.transaction() as db:
        db.get_one(TeamMember, (UUID(team), manager_id)).active = False
    assert manager.post(endpoint, json=request).status_code == 403
