from concurrent.futures import ThreadPoolExecutor
from typing import Any, Never, cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from test_manual_work import manual_input
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import TICKETS, create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.tickets.models import Ticket
from app.modules.work_management import plans
from app.modules.work_management.models import PlanCarryover, PlanVersion, WorkTask


def setup_plan(
    database: Database,
) -> tuple[TestClient, dict[str, str], dict[str, Any], dict[str, Any]]:
    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, owner = TestClient(app, base_url=ORIGIN), TestClient(app, base_url=ORIGIN)
    _, admin_headers = actor(database, admin, "ADMIN")
    _, owner_headers = actor(database, owner, "REQUESTER")
    ticket = create_ticket(owner, owner_headers, category, "Versioned plan test")
    body = manual_input("")
    body["tasks"][0]["required_skill_ids"] = []
    response = command(admin, f"{TICKETS}/{ticket['id']}/plans", admin_headers, body)
    assert response.status_code == 201, response.text
    return admin, admin_headers, ticket, response.json()


def activation(
    plan: dict[str, Any], ticket_version: int, effective: str | None
) -> dict[str, Any]:
    return {
        "plan_version_id": plan["plan_version_id"],
        "expectedVersion": ticket_version,
        "expected_effective_version_id": effective,
    }


def next_draft(
    client: TestClient,
    headers: dict[str, str],
    ticket: dict[str, Any],
    plan: dict[str, Any],
    version: int,
) -> dict[str, Any]:
    body = manual_input("")
    body["tasks"][0]["required_skill_ids"] = []
    body.update(plan_id=plan["id"], expectedVersion=version)
    response = command(client, f"{TICKETS}/{ticket['id']}/plans", headers, body)
    assert response.status_code == 201, response.text
    return cast(dict[str, Any], response.json())


def test_activation_rolls_back_and_replays(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, headers, ticket, draft = setup_plan(database)
    url = f"/api/v1/plans/{draft['id']}/activate"
    body = activation(draft, 1, None)
    keyed = {**headers, "Idempotency-Key": "activate-retry"}

    def fail(db: Session, **kwargs: object) -> Never:
        db.flush()
        raise SQLAlchemyError("Synthetic activation failure")

    with monkeypatch.context() as patch:
        patch.setattr(plans, "write_audit", fail)
        assert admin.post(url, json=body, headers=keyed).status_code == 503
    with database.session() as db:
        version = db.get(PlanVersion, UUID(draft["plan_version_id"]))
        source = db.get(Ticket, UUID(ticket["id"]))
        assert version and version.state == "Draft"
        assert source and source.version == 1
    response = admin.post(url, json=body, headers=keyed)
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "Effective"
    assert admin.post(url, json=body, headers=keyed).json() == response.json()


def test_competing_activations_have_one_effective_version(database: Database) -> None:
    admin, headers, ticket, first = setup_plan(database)
    second = next_draft(admin, headers, ticket, first, 1)
    url = f"/api/v1/plans/{first['id']}/activate"

    def run(plan: dict[str, Any]) -> int:
        with TestClient(admin.app, base_url=ORIGIN) as client:
            client.cookies.update(admin.cookies)
            return command(client, url, headers, activation(plan, 1, None)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, [first, second]))
    assert sorted(results) == [200, 409]
    with database.session() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(PlanVersion)
                .where(PlanVersion.state == "Effective")
            )
            == 1
        )
        assert db.scalar(select(func.count()).select_from(WorkTask)) == 2


def test_carryover_preserves_identity_and_requires_review(database: Database) -> None:
    admin, headers, ticket, first = setup_plan(database)
    url = f"/api/v1/plans/{first['id']}/activate"
    assert command(admin, url, headers, activation(first, 1, None)).status_code == 200
    task_id = UUID(first["tasks"][0]["id"])
    with database.transaction() as db:
        task = db.get(WorkTask, task_id)
        assert task
        task.assignment_locked = True
        task.status = "In Progress"
        task.result = "Existing human progress"
        old = (
            task.assignee_id,
            task.remaining_minutes,
            task.version,
            task.plan_version_id,
        )
    second = next_draft(admin, headers, ticket, first, 2)
    body = activation(second, 2, first["plan_version_id"])
    rejected = command(admin, url, headers, body)
    assert (
        rejected.status_code == 409 and rejected.json()["code"] == "CARRYOVER_REQUIRED"
    )
    body["carryover"] = [{"id": str(task_id), "expectedVersion": 9}]
    assert command(admin, url, headers, body).json()["code"] == "STALE_CARRYOVER"
    body["carryover"][0]["expectedVersion"] = 1
    accepted = command(admin, url, headers, body)
    assert accepted.status_code == 200, accepted.text
    assert len(accepted.json()["tasks"]) == 2
    with database.session() as db:
        task = db.get(WorkTask, task_id)
        assert (
            task
            and (
                task.assignee_id,
                task.remaining_minutes,
                task.version,
                task.plan_version_id,
            )
            == old
        )
        assert task.status == "In Progress" and task.assignment_locked
        assert task.result == "Existing human progress"
        assert db.get(PlanCarryover, (UUID(second["plan_version_id"]), task_id))
        previous = db.get(PlanVersion, UUID(first["plan_version_id"]))
        assert previous and previous.state == "Superseded"


def test_activation_rejects_unverified_effort_and_cross_version_edges(
    database: Database,
) -> None:
    from sqlalchemy.exc import IntegrityError

    from app.modules.work_management.models import TaskDependency

    admin, headers, ticket, first = setup_plan(database)
    second = next_draft(admin, headers, ticket, first, 1)
    first_task = UUID(first["tasks"][0]["id"])
    with pytest.raises(IntegrityError), database.transaction() as db:
        db.add(
            TaskDependency(
                plan_version_id=UUID(first["plan_version_id"]),
                task_id=first_task,
                predecessor_id=UUID(second["tasks"][0]["id"]),
            )
        )
    with database.transaction() as db:
        task = db.get(WorkTask, first_task)
        assert task
        task.effort_evidence_ref = " "
    response = command(
        admin,
        f"/api/v1/plans/{first['id']}/activate",
        headers,
        activation(first, 1, None),
    )
    assert (
        response.status_code == 409 and response.json()["code"] == "UNVERIFIED_EFFORT"
    )
    with database.session() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(PlanVersion)
                .where(PlanVersion.state == "Effective")
            )
            == 0
        )


def test_readiness_rechecks_effective_version_and_cancelled_predecessor(
    database: Database,
) -> None:

    admin, headers, ticket, first = setup_plan(database)
    successor = UUID(first["tasks"][0]["id"])
    url = f"/api/v1/tasks/{successor}/transitions"
    draft = command(
        admin, url, headers, {"expectedVersion": 1, "target_status": "Ready"}
    )
    assert draft.status_code == 409 and draft.json()["code"] == "PLAN_NOT_EFFECTIVE"
    assert (
        command(
            admin,
            f"/api/v1/plans/{first['id']}/activate",
            headers,
            activation(first, 1, None),
        ).status_code
        == 200
    )
    from app.modules.work_management.models import TaskDependency

    with database.transaction() as db:
        original = db.get(WorkTask, successor)
        assert original
        predecessor = WorkTask(
            **{
                column.name: getattr(original, column.name)
                for column in WorkTask.__table__.columns
            }
        )
        predecessor.id = uuid4()
        predecessor.status = "Cancelled"
        db.add(predecessor)
        db.flush()
        db.add(
            TaskDependency(
                plan_version_id=original.plan_version_id,
                task_id=successor,
                predecessor_id=predecessor.id,
            )
        )
    cancelled = command(
        admin, url, headers, {"expectedVersion": 1, "target_status": "Ready"}
    )
    assert (
        cancelled.status_code == 409
        and cancelled.json()["code"] == "PREDECESSORS_INCOMPLETE"
    )
    replacement = next_draft(admin, headers, ticket, first, 2)
    assert (
        command(
            admin,
            f"/api/v1/plans/{first['id']}/activate",
            headers,
            activation(replacement, 2, first["plan_version_id"]),
        ).status_code
        == 200
    )
    stale = command(
        admin, url, headers, {"expectedVersion": 1, "target_status": "Ready"}
    )
    assert stale.status_code == 409 and stale.json()["code"] == "TASK_READ_ONLY"


def test_waiting_start_observes_concurrent_plan_activation(database: Database) -> None:
    from threading import Event

    from app.infrastructure.clock import utc_now
    from app.modules.auth.models import Account
    from app.modules.tickets.assignment import lock_ticket

    admin, headers, ticket, first = setup_plan(database)
    activate_url = f"/api/v1/plans/{first['id']}/activate"
    assert (
        command(admin, activate_url, headers, activation(first, 1, None)).status_code
        == 200
    )
    second = next_draft(admin, headers, ticket, first, 2)
    task_id = UUID(first["tasks"][0]["id"])
    with database.transaction() as db:
        task = db.get(WorkTask, task_id)
        assert task
        task.status = "Ready"
    started = Event()

    def start_task() -> tuple[int, str]:
        with TestClient(admin.app, base_url=ORIGIN) as client:
            client.cookies.update(admin.cookies)
            started.set()
            result = command(
                client,
                f"/api/v1/tasks/{task_id}/transitions",
                headers,
                {"expectedVersion": 1, "target_status": "In Progress"},
            )
            return result.status_code, result.json()["code"]

    with ThreadPoolExecutor(max_workers=1) as pool:
        with database.transaction() as db:
            lock_ticket(db, UUID(ticket["id"]))
            manager = db.scalar(select(Account).where(Account.role == "ADMIN"))
            assert manager
            future = pool.submit(start_task)
            assert started.wait(5)
            plans.activate_plan(
                db,
                manager,
                UUID(first["id"]),
                plans.PlanActivation.model_validate(
                    activation(second, 2, first["plan_version_id"])
                ),
                utc_now,
            )
        assert future.result(timeout=10) == (409, "TASK_READ_ONLY")
