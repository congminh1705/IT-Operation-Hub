from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_workflow_templates import URL, draft_body

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.automation.policies import allow_effect


def test_policy_requires_live_grant(database: Database) -> None:
    _, team = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(AuthService(database), SETTINGS)
    with (
        TestClient(app, base_url=ORIGIN) as admin,
        TestClient(app, base_url=ORIGIN) as manager,
    ):
        admin_id, headers = actor(database, admin, "ADMIN")
        _, manager_headers = actor(database, manager, "IT_MANAGER")
        draft = command(admin, URL, headers, draft_body()).json()
        assert (
            command(
                admin,
                f"{URL}/versions/{draft['id']}/publish",
                headers,
                {"expectedVersion": 1},
            ).status_code
            == 200
        )
        url = "/api/v1/automation/policies"
        body = {
            "workflow_version_id": draft["id"],
            "team_ids": [team],
            "priorities": ["P2"],
            "actions": ["assign"],
            "assignment_limit": 1,
            "starts_at": (now - timedelta(minutes=1)).isoformat(),
            "expires_at": (now + timedelta(hours=1)).isoformat(),
        }
        assert command(manager, url, manager_headers, body).status_code == 403
        assert (
            command(
                admin, url, headers, {**body, "grantor_id": str(admin_id)}
            ).status_code
            == 422
        )
        assert (
            command(admin, url, headers, {**body, "actions": ["shell"]}).status_code
            == 422
        )
        result = command(admin, url, headers, body)
        assert result.status_code == 201, result.text
        row = result.json()
        assert row["workflow_published"] and not row["enabled"] and not row["available"]
        response = admin.patch(
            f"{url}/{row['id']}",
            headers={**headers, "Idempotency-Key": "enable-policy"},
            json={"expectedVersion": 1, "enabled": True},
        )
        assert response.status_code == 200 and response.json()["available"], (
            response.text
        )
        with database.transaction() as db:
            args = (db, UUID(row["id"]), 2, UUID(draft["id"]), UUID(team))
            assert allow_effect(*args, "P2", "assign", 0, lambda: now)
            assert not allow_effect(*args, "P2", "assign", 1, lambda: now)
            assert not allow_effect(*args, "P1", "assign", 0, lambda: now)
            assert not allow_effect(
                *args, "P2", "assign", 0, lambda: now + timedelta(hours=2)
            )
            grantor = db.get(Account, admin_id)
            assert grantor
            grantor.active = False
            db.flush()
            assert not allow_effect(*args, "P2", "assign", 0, lambda: now)
