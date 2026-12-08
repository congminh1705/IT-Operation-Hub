from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_workflow_templates import URL, draft_body

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember


def test_native_lists_keep_owner_grant_and_current_team_scope(
    database: Database,
) -> None:
    _, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, manager, other, tech = [TestClient(app, base_url=ORIGIN) for _ in range(4)]
    _, admin_headers = actor(database, admin, "ADMIN")
    manager_id, headers = actor(database, manager, "IT_MANAGER")
    actor(database, other, "IT_MANAGER")
    actor(database, tech, "TECHNICIAN")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=manager_id, active=True))
    workflow = command(manager, URL, headers, draft_body()).json()
    command(
        manager,
        f"{URL}/versions/{workflow['id']}/publish",
        headers,
        {"expectedVersion": 1},
    )
    command(admin, URL, admin_headers, draft_body())
    assert manager.get(URL).json()["total"] == 1
    assert other.get(URL).json()["total"] == 0
    assert admin.get(URL, params={"page_size": 1}).json()["total"] == 2
    assert tech.get(URL).status_code == 403
    now = datetime.now(UTC)
    response = command(
        manager,
        "/api/v1/automation/policies",
        headers,
        {
            "workflow_version_id": workflow["id"],
            "starts_at": (now - timedelta(minutes=1)).isoformat(),
            "expires_at": (now + timedelta(days=1)).isoformat(),
            "team_ids": [team],
            "priorities": ["P3"],
            "actions": ["assign"],
            "assignment_limit": 1,
        },
    )
    assert response.status_code == 201, response.text
    policy = response.json()
    policies = "/api/v1/automation/policies"
    assert manager.get(policies).json()["items"] == [
        manager.get(f"{policies}/{policy['id']}").json()
    ]
    assert other.get(policies).json()["total"] == 0
    assert tech.get(policies).status_code == 403
    lookups = "/api/v1/lookups?kind=automation_teams"
    assert manager.get(lookups).json()["total"] == 1
    assert other.get(lookups).json()["total"] == 0
    assert tech.get(lookups).status_code == 403
    with database.transaction() as db:
        member = db.get(TeamMember, (UUID(team), manager_id))
        assert member is not None
        member.active = False
    assert manager.get(policies).json()["total"] == 0
    assert manager.get(lookups).json()["total"] == 0
    assert manager.get(f"{policies}/{policy['id']}").status_code == 403
