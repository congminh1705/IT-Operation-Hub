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
