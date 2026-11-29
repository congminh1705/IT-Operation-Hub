from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.infrastructure.events import Actor, SafeFacts, Target, enqueue_event
from app.infrastructure.models import DomainEvent, OutboxDelivery
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.organization.models import Team, TeamMember
from app.modules.tickets.models import Ticket

RUNS = "/api/v1/automation/runs"


def test_runs_are_scoped_and_project_only_safe_provenance(database: Database) -> None:
    category, team = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(AuthService(database), SETTINGS)
    admin, manager, requester = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    admin_id, _ = actor(database, admin, "ADMIN")
    manager_id, _ = actor(database, manager, "IT_MANAGER")
    _, requester_headers = actor(database, requester, "REQUESTER")
    authorized = create_ticket(
        requester, requester_headers, category, "Scoped trace ticket"
    )
    hidden = create_ticket(
        requester, requester_headers, category, "Hidden trace ticket"
    )

    with database.transaction() as db:
        second = Team(
            id=uuid4(),
            name="Hidden team",
            name_key="hidden team",
            active=True,
            intake=False,
            version=1,
        )
        db.add(second)
        db.flush()
        db.add(TeamMember(team_id=UUID(team), account_id=manager_id, active=True))
        db.get_one(Ticket, UUID(hidden["id"])).team_id = second.id
        ids = []
        for ticket in (authorized, hidden):
            row = db.get_one(Ticket, UUID(ticket["id"]))
            ids.append(
                enqueue_event(
                    db,
                    actor=Actor("user", admin_id),
                    target=Target("ticket", row.id),
                    event_type="ticket.priority_changed",
                    schema_version=1,
                    aggregate_version=row.version,
                    correlation_id=uuid4(),
                    handlers=("automation.affected_work",),
                    clock=lambda: now,
                )
            )
        policy_id = uuid4()
        for ticket in (authorized, hidden):
            action_id = enqueue_event(
                db,
                actor=Actor("user", admin_id),
                target=Target("ticket", UUID(ticket["id"])),
                event_type="automation.exception_review_requested",
                schema_version=1,
                aggregate_version=1,
                correlation_id=uuid4(),
                causation_id=ids[0],
                handlers=("fixture.review",),
                facts=SafeFacts(
                    policy_id=policy_id, policy_version=2, grantor_id=admin_id
                ),
                clock=lambda: now,
            )
            action = db.get_one(DomainEvent, action_id)
            action.payload = {**action.payload, "private_note": "never-return-this"}
        db.flush()
        runs = {
            r.event_id: r.id
            for r in db.scalars(
                select(OutboxDelivery).where(OutboxDelivery.event_id.in_(ids))
            )
        }

    assert requester.get(RUNS).status_code == 403
    assert requester.get(f"{RUNS}/{runs[ids[0]]}").status_code == 403
    assert admin.get(RUNS).json()["total"] == 2
    page = manager.get(RUNS, params={"page_size": 1}).json()
    assert page["total"] == len(page["items"]) == 1
    assert page["items"][0]["id"] == str(runs[ids[0]])
    assert manager.get(f"{RUNS}/{runs[ids[1]]}").status_code == 404
    response = manager.get(f"{RUNS}/{runs[ids[0]]}")
    assert response.status_code == 200, response.text
    assert "never-return-this" not in response.text
    detail = response.json()
    assert detail["status"] == "Queued"
    assert detail["action_count"] == 1
    assert detail["actions"][0]["execution_status"] == "AwaitingApproval"
    assert detail["actions"][0]["policy_id"] == str(policy_id)
    assert detail["usage_cost_usd"] is None
