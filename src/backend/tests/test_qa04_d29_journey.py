"""Synthetic organizational verification plus actual native D-29 domain effects."""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.infrastructure.models import AuditLog
from app.main import create_app
from app.modules.auth.http import AuthSettings
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.organization.models import Department, TeamMember
from app.modules.tickets.models import Ticket
from app.modules.users.provisioning import ProvisioningVerification


def test_d29_ticket_verification_account_and_head_acceptance(
    database: Database,
) -> None:
    category, team = prepare_catalog(database)
    settings = AuthSettings(
        SETTINGS.origins, blocked_passwords=frozenset({"blocked synthetic phrase"})
    )
    app = create_app(AuthService(database), settings)
    with (
        TestClient(app, base_url=ORIGIN) as head,
        TestClient(app, base_url=ORIGIN) as admin,
        TestClient(app, base_url=ORIGIN) as technician,
    ):
        head_id, head_headers = actor(database, head, "REQUESTER")
        admin_id, admin_headers = actor(database, admin, "ADMIN")
        technician_id, tech_headers = actor(database, technician, "TECHNICIAN")
        department_id, proof_id = uuid4(), uuid4()
        email = "qa04-new-person@synthetic.invalid"
        initial = "QA04 temporary synthetic credential"
        with database.transaction() as db:
            db.add(
                Department(
                    id=department_id,
                    code=department_id.hex,
                    name="Synthetic department",
                    name_key="synthetic department",
                    active=True,
                    version=1,
                )
            )
            db.add(
                TeamMember(team_id=UUID(team), account_id=technician_id, active=True)
            )
        created = command(
            head,
            "/api/v1/tickets",
            head_headers,
            {
                **ticket_payload(category),
                "type": "SERVICE_REQUEST",
                "title": "Synthetic D-29 new person account",
                "description": "Department-head request for qa04-new-person@synthetic.invalid;Requester role;no password in the ticket.",
            },
        )
        assert created.status_code == 201, created.text
        ticket = created.json()
        path = "/api/v1/tickets/" + ticket["id"]
        assert ticket["requester_id"] == str(head_id)
        with database.session() as db:
            assert db.scalar(select(Account.id).where(Account.email == email)) is None
            created_at = db.get_one(Ticket, UUID(ticket["id"])).created_at
        # This is a labeled synthetic Admin verification, not proof of real HR authority.
        # Crucially it points to the actual request, not an unrelated fixture UUID.
        with database.transaction() as db:
            db.add(
                ProvisioningVerification(
                    id=proof_id,
                    source_kind="D29_REQUEST",
                    source_id=UUID(ticket["id"]),
                    email=email,
                    department_id=department_id,
                    role="REQUESTER",
                    verified_by=admin_id,
                    active=True,
                )
            )
        payload = {
            "email": email,
            "display_name": "Synthetic new colleague",
            "department_id": str(department_id),
            "verification_id": str(proof_id),
            "initial_password": initial,
        }
        assert command(head, "/api/v1/users", head_headers, payload).status_code == 403
        account = command(admin, "/api/v1/users", admin_headers, payload)
        assert account.status_code == 201, account.text
        assert initial not in account.text and account.json()["role"] == "REQUESTER"
        unchanged = head.get(path).json()
        assert unchanged["status"] == "New" and unchanged["requester_id"] == str(
            head_id
        )
        assert (
            unchanged["sla"]["response"]["budget_seconds"]
            == ticket["sla"]["response"]["budget_seconds"]
        )
        with database.session() as db:
            assert db.get_one(Ticket, UUID(ticket["id"])).created_at == created_at
            proof = db.get_one(ProvisioningVerification, proof_id)
            assert proof.source_id == UUID(ticket["id"])
            assert proof.consumed_account_id == UUID(account.json()["id"])
            assert (
                db.get_one(Account, proof.consumed_account_id).password_hash != initial
            )
            assert initial not in str(
                [row.before_after_redacted for row in db.scalars(select(AuditLog))]
            )
        claim = command(
            technician,
            path + "/assignment",
            tech_headers,
            {
                "expectedVersion": unchanged["version"],
                "team_id": team,
                "assignee_id": str(technician_id),
            },
        )
        assert claim.status_code == 200, claim.text
        current = claim.json()
        for status, message in [
            ("Open", None),
            ("In Progress", None),
            (
                "Resolved",
                "Account created;credentials handed over through the approved synthetic channel,not this ticket.",
            ),
        ]:
            result = command(
                technician,
                path + "/transitions",
                tech_headers,
                {
                    "expectedVersion": current["version"],
                    "target_status": status,
                    **({"public_message": message} if message else {}),
                },
            )
            assert result.status_code == 200, result.text
            current = result.json()
        closed = command(
            head,
            path + "/transitions",
            head_headers,
            {"expectedVersion": current["version"], "target_status": "Closed"},
        )
        assert closed.status_code == 200, closed.text
        assert closed.json()["status"] == "Closed"
        assert closed.json()["requester_id"] == str(head_id)
        comments = head.get(path + "/comments")
        assert comments.status_code == 200 and initial not in comments.text
