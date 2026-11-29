from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_manual_work import manual_input
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import TICKETS, create_ticket
from test_workflow_templates import URL, draft_body

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.automation.policies import AutomationPolicy
from app.modules.automation.proposals import (
    ExceptionProposal,
    ExceptionSnapshot,
    Impact,
    VersionReference,
    store_exception_snapshot,
)
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import PlanVersion, WorkTask
from app.modules.workforce.models import WorkforceSkills


def test_exception_snapshot_persists_only_structured_current_evidence(
    database: Database,
) -> None:
    category, team = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(AuthService(database), SETTINGS)
    with (
        TestClient(app, base_url=ORIGIN) as client,
        TestClient(app, base_url=ORIGIN) as requester,
    ):
        admin_id, headers = actor(database, client, "ADMIN")
        _, requester_headers = actor(database, requester, "REQUESTER")
        ticket = create_ticket(
            requester, requester_headers, category, "Private requester content"
        )
        skill = command(
            client, "/api/v1/workforce/skills", headers, {"name": "Proposal skill"}
        ).json()["id"]
        plan_response = command(
            client, f"{TICKETS}/{ticket['id']}/plans", headers, manual_input(skill)
        )
        assert plan_response.status_code == 201, plan_response.text
        workflow_id = command(client, URL, headers, draft_body()).json()["id"]
        assert (
            command(
                client,
                f"{URL}/versions/{workflow_id}/publish",
                headers,
                {"expectedVersion": 1},
            ).status_code
            == 200
        )

    with database.transaction() as session:
        plan = session.scalars(select(PlanVersion)).one()
        task = session.scalars(select(WorkTask)).one()
        ticket_row = session.scalars(select(Ticket)).one()
        plan.workflow_version_id = UUID(workflow_id)
        plan.state = "Effective"
        policy = AutomationPolicy(
            id=uuid4(),
            workflow_version_id=UUID(workflow_id),
            grantor_id=admin_id,
            version=1,
            enabled=True,
            starts_at=now - timedelta(minutes=1),
            expires_at=now + timedelta(hours=1),
            scope={
                "team_ids": [team],
                "priorities": ["P2"],
                "actions": ["assign"],
                "assignment_limit": 1,
            },
        )
        session.add(policy)
        session.flush()
        session.add(WorkforceSkills(account_id=admin_id, version=1))
        snapshot = ExceptionSnapshot(
            ticket=VersionReference(id=ticket_row.id, version=ticket_row.version),
            plan=VersionReference(id=plan.id, version=plan.version),
            task=VersionReference(id=task.id, version=task.version),
            policy=VersionReference(id=policy.id, version=1),
            workforce=(VersionReference(id=admin_id, version=1),),
            sources=(VersionReference(id=task.id, version=task.version),),
            before=Impact(
                assignee_id=task.assignee_id,
                minutes=task.remaining_minutes,
                team_id=task.team_id,
            ),
            proposed=Impact(
                assignee_id=admin_id,
                minutes=task.remaining_minutes,
                team_id=task.team_id,
            ),
            reason="capacity",
            impact_summary="Capacity exception",
        )
        proposal = store_exception_snapshot(
            session, snapshot, now + timedelta(hours=2), clock=lambda: now
        )
        assert proposal.expires_at == policy.expires_at

    with database.session() as session:
        stored = session.scalars(select(ExceptionProposal)).one()
        assert stored.snapshot == snapshot.model_dump(mode="json")
        assert "Private requester content" not in str(stored.snapshot)
        assert stored.decision_status == stored.execution_status == "Pending"

    with (
        pytest.raises(TicketCommandRejected, match="STALE_APPROVAL_SNAPSHOT"),
        database.transaction() as session,
    ):
        task = session.scalars(select(WorkTask)).one()
        task.version += 1
        session.flush()
        store_exception_snapshot(
            session, snapshot, now + timedelta(hours=1), clock=lambda: now
        )
