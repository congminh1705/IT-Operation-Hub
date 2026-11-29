from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import TICKETS, create_ticket
from test_workflow_templates import URL, draft_body

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.automation.policies import allow_effect, commit_policy_effect
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import WorkTask


def test_policy_requires_live_grant(database: Database) -> None:
    category, team = prepare_catalog(database)
    now = datetime.now(UTC)
    provider_ready = False
    app = create_app(
        AuthService(database), SETTINGS, assistant_readiness=lambda: provider_ready
    )
    with (
        TestClient(app, base_url=ORIGIN) as admin,
        TestClient(app, base_url=ORIGIN) as manager,
        TestClient(app, base_url=ORIGIN) as requester,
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
        _, requester_headers = actor(database, requester, "REQUESTER")
        ticket = create_ticket(
            requester, requester_headers, category, "Policy task scope"
        )
        plan_response = command(
            admin,
            f"{TICKETS}/{ticket['id']}/plans",
            headers,
            {
                "expectedVersion": 1,
                "goal": "Resolve ticket",
                "workflow_version_id": draft["id"],
                "tasks": [
                    {
                        **draft_body()["steps"][0],
                        "starts_at": "2026-11-25T08:00:00+07:00",
                        "ends_at": "2026-11-25T09:00:00+07:00",
                    }
                ],
            },
        )
        assert plan_response.status_code == 201, plan_response.text
        plan = plan_response.json()
        assert (
            command(
                admin,
                f"/api/v1/plans/{plan['id']}/activate",
                headers,
                {
                    "plan_version_id": plan["plan_version_id"],
                    "expectedVersion": 1,
                    "expected_effective_version_id": None,
                },
            ).status_code
            == 200
        )
        task_id = UUID(plan["tasks"][0]["id"])
        with database.transaction() as db:
            db.get_one(Ticket, UUID(ticket["id"])).priority = "P2"
            task_version = db.get_one(WorkTask, task_id).version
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
        assert response.json()["assistant_available"] is False
        provider_ready = True
        projection = admin.get(f"{url}/{row['id']}").json()
        assert projection["assistant_available"] and projection["available"]
        provider_ready = False
        intent = uuid4()

        def apply(db: Session) -> None:
            assert db.in_transaction()

        def fail(db: Session) -> None:
            raise RuntimeError("Synthetic rollback")

        def use(key: UUID, callback: Callable[[Session], None]) -> bool:
            with database.transaction() as db:
                return commit_policy_effect(
                    db,
                    UUID(row["id"]),
                    key,
                    2,
                    UUID(draft["id"]),
                    UUID(team),
                    "P2",
                    "assign",
                    lambda: now,
                    callback,
                    task_id=task_id,
                    expected_task_version=task_version,
                )

        with database.transaction() as db:
            db.get_one(WorkTask, task_id).assignment_locked = True
        assert not use(uuid4(), apply)
        with database.transaction() as db:
            task = db.get_one(WorkTask, task_id)
            task.assignment_locked = False
            task.version += 1
        assert not use(uuid4(), fail)
        task_version += 1
        with pytest.raises(RuntimeError):
            use(intent, fail)
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(lambda key: use(key, apply), [intent, uuid4()])) == [
                False,
                True,
            ]
        assert not use(intent, apply)
        narrowed = {
            "team_ids": [team],
            "priorities": ["P3"],
            "actions": ["assign"],
            "assignment_limit": 1,
        }
        stale = admin.patch(
            f"{url}/{row['id']}",
            headers={**headers, "Idempotency-Key": "stale-edit"},
            json={"expectedVersion": 1, "enabled": True, "scope": narrowed},
        )
        assert stale.status_code == 409
        outside = admin.patch(
            f"{url}/{row['id']}",
            headers={**headers, "Idempotency-Key": "outside-edit"},
            json={
                "expectedVersion": 2,
                "enabled": False,
                "scope": {**narrowed, "team_ids": [str(uuid4())]},
            },
        )
        assert outside.status_code == 403
        edited = admin.patch(
            f"{url}/{row['id']}",
            headers={**headers, "Idempotency-Key": "edit-policy"},
            json={"expectedVersion": 2, "enabled": True, "scope": narrowed},
        )
        assert edited.status_code == 200 and edited.json()["scope"]["priorities"] == [
            "P3"
        ]
        disabled = admin.patch(
            f"{url}/{row['id']}",
            headers={**headers, "Idempotency-Key": "disable-policy"},
            json={
                "expectedVersion": 3,
                "enabled": False,
                "scope": {**narrowed, "assignment_limit": 3},
            },
        )
        assert disabled.status_code == 200
        with database.transaction() as db:
            db.get_one(Ticket, UUID(ticket["id"])).priority = "P3"
            assert not commit_policy_effect(
                db,
                UUID(row["id"]),
                uuid4(),
                4,
                UUID(draft["id"]),
                UUID(team),
                "P3",
                "assign",
                lambda: now,
                fail,
                task_id=task_id,
                expected_task_version=task_version,
            )
        enabled = admin.patch(
            f"{url}/{row['id']}",
            headers={**headers, "Idempotency-Key": "enable-again"},
            json={"expectedVersion": 4, "enabled": True, "scope": narrowed},
        )
        assert enabled.status_code == 200
        with database.transaction() as db:
            args = (db, UUID(row["id"]), 5, UUID(draft["id"]), UUID(team))
            assert allow_effect(*args, "P3", "assign", 0, lambda: now)
            assert not allow_effect(*args, "P3", "assign", 1, lambda: now)
            assert not allow_effect(*args, "P1", "assign", 0, lambda: now)
            assert not allow_effect(
                *args, "P3", "assign", 0, lambda: now + timedelta(hours=2)
            )
            grantor = db.get(Account, admin_id)
            assert grantor
            grantor.active = False
            db.flush()
            assert not allow_effect(*args, "P3", "assign", 0, lambda: now)


def test_reminder_rechecks_recipient_and_cadence(database: Database) -> None:
    from test_ticket_reads import TICKETS, create_ticket

    from app.modules.organization.models import TeamMember
    from app.modules.work_management.models import WorkTask

    category, team = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(AuthService(database), SETTINGS)
    admin, requester, technician = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, headers = actor(database, admin, "ADMIN")
    _, requester_headers = actor(database, requester, "REQUESTER")
    tech_id, _ = actor(database, technician, "TECHNICIAN")
    ticket = create_ticket(requester, requester_headers, category, "Reminder scope")
    template = draft_body()
    draft = command(admin, URL, headers, template).json()
    assert (
        command(
            admin,
            f"{URL}/versions/{draft['id']}/publish",
            headers,
            {"expectedVersion": 1},
        ).status_code
        == 200
    )
    plan = command(
        admin,
        f"{TICKETS}/{ticket['id']}/plans",
        headers,
        {
            "expectedVersion": 1,
            "goal": "Resolve ticket",
            "workflow_version_id": draft["id"],
            "tasks": [
                {
                    **template["steps"][0],
                    "starts_at": "2026-11-25T08:00:00+07:00",
                    "ends_at": "2026-11-25T09:00:00+07:00",
                }
            ],
        },
    ).json()
    assert (
        command(
            admin,
            f"/api/v1/plans/{plan['id']}/activate",
            headers,
            {
                "plan_version_id": plan["plan_version_id"],
                "expectedVersion": 1,
                "expected_effective_version_id": None,
            },
        ).status_code
        == 200
    )
    task_id = UUID(plan["tasks"][0]["id"])
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech_id, active=True))
        task = db.get(WorkTask, task_id)
        assert task
        task.assignee_id = tech_id
    url = "/api/v1/automation/policies"
    policy = command(
        admin,
        url,
        headers,
        {
            "workflow_version_id": draft["id"],
            "team_ids": [team],
            "priorities": [ticket["priority"]],
            "actions": ["deadline_reminder"],
            "reminder_limit": 3,
            "reminder_interval_minutes": 30,
            "reminder_recipient": "assignee",
            "starts_at": (now - timedelta(minutes=1)).isoformat(),
            "expires_at": (now + timedelta(hours=4)).isoformat(),
        },
    ).json()
    assert (
        admin.patch(
            f"{url}/{policy['id']}",
            headers={**headers, "Idempotency-Key": "enable-reminders"},
            json={"expectedVersion": 1, "enabled": True},
        ).status_code
        == 200
    )

    def send(recipient: UUID, minutes: int) -> bool:
        with database.transaction() as db:
            return commit_policy_effect(
                db,
                UUID(policy["id"]),
                uuid4(),
                2,
                UUID(draft["id"]),
                UUID(team),
                ticket["priority"],
                "deadline_reminder",
                lambda: now + timedelta(minutes=minutes),
                lambda session: None,
                task_id=task_id,
                recipient_id=recipient,
            )

    assert not send(uuid4(), 0)
    assert send(tech_id, 0)
    assert not send(tech_id, 29)
    assert send(tech_id, 30)
    with database.transaction() as db:
        recipient = db.get(Account, tech_id)
        assert recipient
        recipient.active = False
    assert not send(tech_id, 60)
