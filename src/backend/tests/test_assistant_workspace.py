from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_private_assistant import CHATS
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.infrastructure.events import Actor, Target, enqueue_event
from app.infrastructure.models import OutboxDelivery
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.automation.proposals import (
    ExceptionProposal,
    ExceptionSnapshot,
    Impact,
    VersionReference,
)
from app.modules.workforce.calendar import Interval

WORKSPACE = "/api/v1/assistant/workspace"


@pytest.fixture
def workspace_fixture(
    database: Database,
) -> tuple[
    TestClient,
    TestClient,
    TestClient,
    TestClient,
    TestClient,
    UUID,
    dict[str, str],
    dict[str, Any],
]:
    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, requester, outsider, tech, manager = (
        TestClient(app, base_url=ORIGIN) for _ in range(5)
    )
    admin_id, ah = actor(database, admin, "ADMIN")
    _, rh = actor(database, requester, "REQUESTER")
    actor(database, outsider, "REQUESTER")
    actor(database, tech, "TECHNICIAN")
    actor(database, manager, "IT_MANAGER")
    ticket = create_ticket(requester, rh, category, "Workspace public fixture")
    return admin, requester, outsider, tech, manager, admin_id, ah, ticket


def test_workspace_polling_is_scoped_and_independent_of_chat(
    database: Database,
    workspace_fixture: tuple[
        TestClient,
        TestClient,
        TestClient,
        TestClient,
        TestClient,
        UUID,
        dict[str, str],
        dict[str, Any],
    ],
) -> None:
    admin, requester, outsider, tech, manager, admin_id, ah, ticket = workspace_fixture
    url = WORKSPACE + "/activity"
    empty = admin.get(url)
    assert empty.status_code == 200, empty.text
    assert empty.json()["runs"]["items"] == []
    assert empty.json()["approvals"]["items"] == []
    assert empty.headers["cache-control"] == "no-store"
    chat = command(admin, CHATS, ah, {"visibility": "PUBLIC"})
    assert chat.status_code == 201, chat.text
    tid = UUID(ticket["id"])
    with database.transaction() as db:
        event_id = enqueue_event(
            db,
            actor=Actor("user", admin_id),
            target=Target("ticket", tid),
            event_type="ticket.priority_changed",
            schema_version=1,
            aggregate_version=ticket["version"],
            handlers=("automation.affected_work",),
            correlation_id=uuid4(),
        )
        db.flush()
        run = db.scalars(
            select(OutboxDelivery).where(OutboxDelivery.event_id == event_id)
        ).one()
        run_id = run.id

    assert (
        admin.delete(
            f"{CHATS}/{chat.json()['id']}",
            headers={**ah, "Idempotency-Key": "close-workspace-chat"},
        ).status_code
        == 204
    )
    response = admin.get(url).json()
    assert response["approvals"]["total"] == 0
    item = next(item for item in response["runs"]["items"] if item["id"] == str(run_id))
    assert item["status"] == "Queued"
    with database.transaction() as db:
        db.get_one(OutboxDelivery, run_id).delivered_at = datetime.now(UTC)
    current = admin.get(url).json()
    item = next(item for item in current["runs"]["items"] if item["id"] == str(run_id))
    assert item["status"] == "Processed"

    public = requester.get(url, params={"ticket_id": str(tid)})
    assert public.status_code == 200, public.text
    assert public.json() == {
        "scope": "REQUESTER",
        "ticket": {
            "id": str(tid),
            "status": ticket["status"],
            "version": ticket["version"],
        },
    }
    assert requester.get(url).json() == {"scope": "REQUESTER", "ticket": None}
    assert outsider.get(url, params={"ticket_id": str(tid)}).status_code == 404
    assert set(tech.get(url).json()) == {"scope", "tasks"}
    assert manager.get(url).json()["runs"]["total"] == 0


def test_run_detail_projects_native_effect_and_full_exception(
    database: Database,
    workspace_fixture: tuple[
        TestClient,
        TestClient,
        TestClient,
        TestClient,
        TestClient,
        UUID,
        dict[str, str],
        dict[str, Any],
    ],
) -> None:
    admin, requester, _, tech, manager, admin_id, _, ticket = workspace_fixture
    tid = UUID(ticket["id"])
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    task_id = uuid4()
    with database.transaction() as db:
        event_id = enqueue_event(
            db,
            actor=Actor("user", admin_id),
            target=Target("ticket", tid),
            event_type="ticket.priority_changed",
            schema_version=1,
            aggregate_version=ticket["version"],
            handlers=("automation.affected_work",),
            correlation_id=uuid4(),
            clock=lambda: now,
        )
        db.flush()
        run = db.scalars(
            select(OutboxDelivery).where(OutboxDelivery.event_id == event_id)
        ).one()
        run_id = run.id
    url = f"{WORKSPACE}/runs/{run_id}"

    def steps() -> dict[str, str]:
        response = admin.get(url)
        assert response.status_code == 200, response.text
        return {step["key"]: step["state"] for step in response.json()["steps"]}

    assert steps() == {
        "trigger": "COMMITTED",
        "evaluation": "CURRENT",
        "effect": "FUTURE",
        "monitor": "FUTURE",
    }
    assert requester.get(url).status_code == 403
    assert tech.get(url).status_code == 403
    assert manager.get(url).status_code == 404

    with database.transaction() as db:
        db.get_one(OutboxDelivery, run_id).delivered_at = now
    assert steps()["effect"] == "UNKNOWN"
    with database.transaction() as db:
        enqueue_event(
            db,
            actor=Actor("user", admin_id),
            target=Target("work_task", task_id),
            event_type="task.assignment_automated",
            schema_version=1,
            aggregate_version=1,
            correlation_id=uuid4(),
            handlers=("test.effect",),
            causation_id=event_id,
        )
    assert steps()["effect"] == "COMMITTED"

    def reference(identifier: UUID | None = None) -> VersionReference:
        return VersionReference(id=identifier or uuid4(), version=1)

    team = UUID(ticket["team_id"])
    snapshot = ExceptionSnapshot(
        ticket=reference(tid),
        plan=reference(),
        task=reference(task_id),
        policy=reference(),
        workforce=(reference(admin_id),),
        sources=(reference(event_id),),
        before=Impact(assignee_id=None, minutes=30, team_id=team),
        proposed=Impact(assignee_id=admin_id, minutes=20, team_id=team),
        proposed_slots=(Interval(starts_at=now, ends_at=now + timedelta(minutes=20)),),
        reason="capacity",
        impact_summary="Reallocate the blocked work",
    )
    proposal_id = uuid4()
    with database.transaction() as db:
        db.add(
            ExceptionProposal(
                id=proposal_id,
                ticket_id=tid,
                snapshot=snapshot.model_dump(mode="json"),
                created_at=now,
                expires_at=now + timedelta(hours=1),
                version=1,
                decision_status="Pending",
                execution_status="Pending",
            )
        )
    assert steps() == {
        "trigger": "COMMITTED",
        "proposal": "COMMITTED",
        "decision": "CURRENT",
        "effect": "FUTURE",
        "monitor": "FUTURE",
    }
    with database.transaction() as db:
        db.get_one(ExceptionProposal, proposal_id).decision_status = "Approved"
    detail = admin.get(url).json()
    exception = detail["exceptions"][0]
    body = detail["surface"]["createSurface"]
    assert body["surfaceId"] == detail["run"]["id"]
    assert body["components"][1]["component"] == "Plan"
    assert "proposal-" + exception["id"] in body["components"][0]["children"]
    assert (
        "candidate-" + exception["id"] in body["components"][0]["children"]
    ) == bool(exception["after_assignee_name"] or exception["after_team_name"])
    assert exception["before"]["minutes"] == 30
    assert exception["after"]["minutes"] == 20
    assert exception["proposed_slots"]
    assert exception["visible_open_tasks"] >= 0
    assert exception["visible_remaining_minutes"] >= 0
    assert exception["decision_status"] == "Approved"
    assert exception["execution_status"] == "Pending"
    assert steps()["effect"] == "CURRENT"

    with database.transaction() as db:
        db.get_one(ExceptionProposal, proposal_id).execution_status = "Conflict"
    assert steps()["effect"] == "FAILED"
    with database.transaction() as db:
        db.get_one(ExceptionProposal, proposal_id).execution_status = "Succeeded"
    assert steps()["effect"] == "COMMITTED"
    assert steps()["monitor"] == "UNKNOWN"
