from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.infrastructure.events import Actor, SafeFacts, Target, enqueue_event
from app.infrastructure.models import DomainEvent, OutboxDelivery
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.automation.proposals import ExceptionProposal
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
        reference = {"id": str(uuid4()), "version": 1}
        impact = {"assignee_id": None, "team_id": team, "minutes": 0}
        db.add(
            ExceptionProposal(
                id=uuid4(),
                ticket_id=UUID(authorized["id"]),
                snapshot={
                    "ticket": {"id": authorized["id"], "version": 1},
                    "plan": reference,
                    "task": reference,
                    "policy": reference,
                    "workforce": [reference],
                    "sources": [{"id": str(ids[0]), "version": 1}],
                    "before": impact,
                    "proposed": impact,
                    "reason": "capacity",
                    "impact_summary": "Fixture proposal",
                },
                created_at=now,
                expires_at=now + timedelta(hours=1),
                version=2,
                decision_status="Approved",
                execution_status="Pending",
            )
        )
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
    assert detail["approvals"][0]["decision_status"] == "Approved"
    assert detail["approvals"][0]["execution_status"] == "Pending"


def test_recovery_requires_live_scope_and_preserves_existing_intent(
    database: Database,
) -> None:
    from app.infrastructure.models import AuditLog
    from app.workers.delivery import MAX_ATTEMPTS, claim_due, consume

    category, team = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    admin, manager, requester = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    admin_id, admin_headers = actor(database, admin, "ADMIN")
    manager_id, manager_headers = actor(database, manager, "IT_MANAGER")
    _, requester_headers = actor(database, requester, "REQUESTER")
    ticket = create_ticket(requester, requester_headers, category, "Recovery fixture")
    ticket_id = UUID(ticket["id"])
    purpose = "automation.affected_work"

    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=manager_id, active=True))
        source = db.get_one(Ticket, ticket_id)
        run_ids = []
        for version in (source.version, source.version, source.version + 1):
            event_id = enqueue_event(
                db,
                actor=Actor("user", admin_id),
                target=Target("ticket", ticket_id),
                event_type="ticket.priority_changed",
                schema_version=1,
                aggregate_version=version,
                correlation_id=uuid4(),
                handlers=(purpose,),
                clock=lambda: now,
            )
            db.flush()
            row = db.scalars(
                select(OutboxDelivery).where(OutboxDelivery.event_id == event_id)
            ).one()
            row.attempt = MAX_ATTEMPTS
            row.dead_at = now
            row.failure_code = "broker_unavailable"
            run_ids.append(row.id)
        source.version += 1
        succeeded = db.get_one(OutboxDelivery, run_ids[1])
        succeeded.dead_at = None
        succeeded.delivered_at = now
        succeeded.effect = {"status": "succeeded"}

    def recover(client: TestClient, headers: dict[str, str], run_id: UUID, mode: str = "RETRY", key: str | None = None) -> Response:
        url = f"{RUNS}/{run_id}"
        view = admin.get(url).json()
        return client.post(
            url + "/retry",
            headers={**headers, "Idempotency-Key": key or str(uuid4())},
            json={"expectedVersion": view["version"], "mode": mode},
        )

    stale, completed, retryable = run_ids
    assert (
        recover(manager, manager_headers, stale).json()["code"]
        == "RUN_RE_EVALUATION_REQUIRED"
    )
    assert (
        recover(admin, admin_headers, completed).json()["code"]
        == "RUN_RECOVERY_UNAVAILABLE"
    )
    first = recover(manager, manager_headers, stale, "RE_EVALUATE")
    assert first.status_code == 202, first.text
    assert (
        recover(manager, manager_headers, stale, "RE_EVALUATE").json()["run_id"]
        == first.json()["run_id"]
    )
    url = f"{RUNS}/{retryable}"
    payload = {"expectedVersion": admin.get(url).json()["version"]}
    key = {"Idempotency-Key": "redrive-once"}
    accepted = manager.post(
        url + "/retry", headers={**manager_headers, **key}, json=payload
    )
    assert accepted.status_code == 202, accepted.text
    second = manager.post(
        url + "/retry", headers={**manager_headers, **key}, json=payload
    )
    assert second.status_code == 202
    assert second.json()["run_id"] == str(retryable)
    assert recover(manager, manager_headers, retryable).status_code == 409

    claims = claim_due(database, (purpose,), now)
    retry = next(claim for claim in claims if claim.delivery_id == retryable)
    assert retry.attempt == MAX_ATTEMPTS + 1
    assert (
        consume(
            database,
            retry.delivery_id,
            MAX_ATTEMPTS,
            {purpose: lambda db, event: {}},
            now,
        )
        is None
    )
    assert consume(
        database,
        retry.delivery_id,
        retry.attempt,
        {purpose: lambda db, event: {"processed": 1}},
        now,
    ) == {"processed": 1}
    with database.transaction() as db:
        records = db.scalars(
            select(AuditLog).where(AuditLog.target_type == "automation_run")
        ).all()
        assert {r.action for r in records} == {
            "automation.run_retry_requested",
            "automation.run_re_evaluation_requested",
        }
        assert len(records) == 2
        membership = db.get_one(TeamMember, (UUID(team), manager_id))
        membership.active = False
    assert (
        manager.post(
            url + "/retry", headers={**manager_headers, **key}, json=payload
        ).status_code
        == 404
    )
