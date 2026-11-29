from typing import Any

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService

URL = "/api/v1/automation/workflows"


def draft_body() -> dict[str, Any]:
    return {
        "title": "Restore service",
        "steps": [
            {
                "title": "Review logs",
                "estimated_minutes": 10,
                "effort_evidence_ref": "Reviewed estimate 1",
                "effort_evidence_version": 1,
                "required_skill_ids": [],
            }
        ],
    }


def test_workflow_draft_checks_provenance_and_scope(database: Database) -> None:
    app = create_app(AuthService(database), SETTINGS)
    manager, outsider, tech = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, manager_headers = actor(database, manager, "IT_MANAGER")
    _, outsider_headers = actor(database, outsider, "IT_MANAGER")
    _, tech_headers = actor(database, tech, "TECHNICIAN")
    body = draft_body()
    assert command(tech, URL, tech_headers, body).status_code == 403
    assert (
        command(
            manager,
            URL,
            manager_headers,
            {**body, "dependencies": [{"task_index": 0, "predecessor_index": 0}]},
        ).status_code
        == 422
    )
    step = body["steps"][0]
    for override in (
        {"estimated_minutes": 0},
        {"effort_evidence_ref": "??"},
    ):
        assert (
            command(
                manager, URL, manager_headers, {**body, "steps": [{**step, **override}]}
            ).status_code
            == 422
        )
    response = command(manager, URL, manager_headers, body)
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["version"] == 1 and row["published_at"] is None and row["verified_by"]
    assert outsider.get(f"{URL}/versions/{row['id']}").status_code == 404
    assert tech.get(f"{URL}/versions/{row['id']}").status_code == 403
    assert (
        command(
            outsider,
            URL,
            outsider_headers,
            {**body, "template_id": row["template_id"], "expectedVersion": 1},
        ).status_code
        == 404
    )


def test_publish_is_serialized_and_preserves_old_content(database: Database) -> None:
    from concurrent.futures import ThreadPoolExecutor

    app = create_app(AuthService(database), SETTINGS)
    with TestClient(app, base_url=ORIGIN) as manager:
        _, headers = actor(database, manager, "IT_MANAGER")
        body = draft_body()
        created = command(manager, URL, headers, body)
        assert created.status_code == 201, created.text
        first = created.json()
        url = f"{URL}/versions/{first['id']}/publish"

        def publish(_: int) -> int:
            with TestClient(app, base_url=ORIGIN) as client:
                client.cookies.update(manager.cookies)
                return command(client, url, headers, {"expectedVersion": 1}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(publish, range(2))) == [200, 409]
        before = manager.get(f"{URL}/versions/{first['id']}").json()
        assert before["published_at"]
        revised = command(
            manager,
            URL,
            headers,
            {
                **body,
                "template_id": first["template_id"],
                "expectedVersion": 1,
                "title": "Revised workflow",
            },
        )
        assert revised.status_code == 201, revised.text
        assert revised.json()["version"] == 2 and revised.json()["published_at"] is None
        assert manager.get(f"{URL}/versions/{first['id']}").json() == before


def test_technician_sees_only_assigned_workflow_projection(database: Database) -> None:
    from uuid import UUID

    from test_ticket_intake import prepare_catalog
    from test_ticket_reads import TICKETS, create_ticket

    from app.modules.organization.models import TeamMember
    from app.modules.work_management.models import WorkTask

    category, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, owner, technician, peer = [
        TestClient(app, base_url=ORIGIN) for _ in range(4)
    ]
    _, headers = actor(database, admin, "ADMIN")
    _, owner_headers = actor(database, owner, "REQUESTER")
    tech_id, _ = actor(database, technician, "TECHNICIAN")
    peer_id, _ = actor(database, peer, "TECHNICIAN")
    ticket = create_ticket(owner, owner_headers, category, "Workflow plan")
    template = draft_body()
    version = command(admin, URL, headers, template).json()
    plan_url = f"{TICKETS}/{ticket['id']}/plans"
    body = {
        "expectedVersion": 1,
        "goal": "Restore service",
        "workflow_version_id": version["id"],
        "tasks": [
            {
                **template["steps"][0],
                "starts_at": "2026-11-25T08:00:00+07:00",
                "ends_at": "2026-11-25T09:00:00+07:00",
            }
        ],
    }
    assert (
        command(admin, plan_url, headers, body).json()["code"]
        == "WORKFLOW_NOT_PUBLISHED"
    )
    assert (
        command(
            admin,
            f"{URL}/versions/{version['id']}/publish",
            headers,
            {"expectedVersion": 1},
        ).status_code
        == 200
    )
    changed = {**body, "tasks": [{**body["tasks"][0], "estimated_minutes": 11}]}
    assert (
        command(admin, plan_url, headers, changed).json()["code"]
        == "WORKFLOW_PLAN_MISMATCH"
    )
    response = command(admin, plan_url, headers, body)
    assert response.status_code == 201, response.text
    task_id = UUID(response.json()["tasks"][0]["id"])
    with database.transaction() as db:
        db.add_all(
            TeamMember(team_id=UUID(team), account_id=id, active=True)
            for id in (tech_id, peer_id)
        )
        task = db.get(WorkTask, task_id)
        assert task
        task.assignee_id = tech_id
    url = f"/api/v1/tasks/{task_id}/workflow"
    assert technician.get(url).json() == {
        "id": version["id"],
        "version": 1,
        "title": template["title"],
    }
    assert peer.get(url).status_code == 404
    assert owner.get(url).status_code == 403
    assert technician.get(f"{URL}/versions/{version['id']}").status_code == 403
