"""Run the INT-01.01 browser suite against an isolated real PostgreSQL schema."""

import os
import secrets
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, select, update
from sqlalchemy.schema import CreateSchema, DropSchema

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.infrastructure.database import Database, create_database_engine
from app.main import create_app
from app.modules.attachments.storage import LocalStorage
from app.modules.auth.http import AuthSettings
from app.modules.auth.models import Account, AuthSession
from app.modules.auth.service import AuthService
from app.modules.organization.models import Department
from app.modules.users.provisioning import ProvisioningVerification

FRONTEND_ORIGIN = "http://127.0.0.1:3101"
BACKEND_ORIGIN = "http://127.0.0.1:8101"
ROLES = ("REQUESTER", "TECHNICIAN", "IT_MANAGER", "ADMIN")


def database() -> Database:
    return Database(
        create_database_engine(
            make_url(os.environ["ITOH_TEST_DATABASE_URL"]).update_query_dict(
                {
                    "options": "-csearch_path=" + os.environ["ITOH_REAL_E2E_SCHEMA"],
                }
            )
        )
    )


def serve() -> None:
    db = database()
    cfg = Config(str(BACKEND / "alembic.ini"))
    with db.engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")
    auth = AuthService(db)
    hashed = auth.hasher.hash(os.environ["ITOH_REAL_E2E_PASSWORD"])
    with db.transaction() as session:
        admin_id = uuid4()
        department_id = uuid4()
        session.add(
            Department(
                id=department_id,
                name="Integration IT",
                code="integration-it",
                name_key="integration it",
                active=True,
                version=1,
            )
        )
        session.flush()
        for role in ROLES:
            session.add(
                Account(
                    id=admin_id if role == "ADMIN" else uuid4(),
                    department_id=department_id,
                    email=f"{role.lower()}@integration.invalid",
                    display_name=f"Integration {role}",
                    role=role,
                    active=True,
                    version=1,
                    password_hash=hashed,
                )
            )
        session.flush()
        session.add(
            ProvisioningVerification(
                id=UUID(os.environ["ITOH_REAL_E2E_VERIFICATION"]),
                source_kind="D29_REQUEST",
                source_id=uuid4(),
                email="provisioned@integration.invalid",
                department_id=department_id,
                role="REQUESTER",
                verified_by=admin_id,
                active=True,
            )
        )
    storage_root = os.environ.get("ITOH_REAL_E2E_ATTACHMENTS")
    application = create_app(
        auth,
        AuthSettings(
            frozenset({FRONTEND_ORIGIN}),
            secure_cookies=False,
            blocked_passwords=frozenset({"blocked integration phrase"}),
        ),
        attachment_storage=LocalStorage(Path(storage_root)) if storage_root else None,
    )
    if os.environ.get("ITOH_REAL_E2E_TICKETS") == "1":
        from test_ticket_intake import prepare_catalog

        from app.modules.organization.models import TeamMember

        _, team = prepare_catalog(db)
        with db.transaction() as session:
            technician = session.scalars(
                select(Account.id).where(Account.role == "TECHNICIAN")
            ).one()
            session.add(
                TeamMember(team_id=UUID(team), account_id=technician, active=True)
            )
    if os.environ.get("ITOH_REAL_E2E_KNOWLEDGE") == "1":
        from app.modules.knowledge.sources import KnowledgeGrant

        with db.transaction() as session:
            people = {row.role: row.id for row in session.scalars(select(Account))}
            collection = uuid4()
            for role, capability in (
                ("IT_MANAGER", "author"),
                ("IT_MANAGER", "access"),
                ("ADMIN", "publish"),
                ("ADMIN", "access"),
            ):
                session.add(
                    KnowledgeGrant(
                        id=uuid4(),
                        collection_id=collection,
                        grantee_id=people[role],
                        granted_by=people["ADMIN"],
                        capability=capability,
                        version=1,
                        expires_at=datetime.now(UTC) + timedelta(hours=8),
                    )
                )
    if os.environ.get("ITOH_INT06_FIXTURE") == "1":
        from int06_fixture import seed_ledger

        seed_ledger(db)
    if os.environ.get("ITOH_INT05_PROVIDER_FIXTURE") == "1":
        from int05_provider_fixture import configure

        application = configure(
            db,
            auth,
            AuthSettings(
                frozenset({FRONTEND_ORIGIN}),
                secure_cookies=False,
                blocked_passwords=frozenset({"blocked integration phrase"}),
            ),
            LocalStorage(Path(storage_root)) if storage_root else None,
        )
    uvicorn.run(application, host="127.0.0.1", port=8101, log_level="warning")


def expire(email: str) -> None:
    db = database()
    with db.transaction() as session:
        account_id = session.scalar(select(Account.id).where(Account.email == email))
        assert account_id is not None
        older = datetime.now(UTC) - timedelta(minutes=2)
        session.execute(
            update(AuthSession)
            .where(
                AuthSession.account_id == account_id, AuthSession.revoked_at.is_(None)
            )
            .values(idle_until=older, expires_at=older)
        )


def run() -> int:
    control = create_database_engine(os.environ["ITOH_TEST_DATABASE_URL"])
    schema = "int01_" + uuid4().hex
    with control.begin() as connection:
        connection.execute(CreateSchema(schema))
    env = {
        **os.environ,
        "ITOH_REAL_E2E_SCHEMA": schema,
        "ITOH_REAL_E2E_VERIFICATION": str(uuid4()),
        "ITOH_REAL_E2E_PASSWORD": secrets.token_urlsafe(24),
        "ITOH_REAL_E2E_PYTHON": sys.executable,
        "ITOH_REAL_E2E_SCRIPT": str(Path(__file__).resolve()),
        "ITOH_REAL_E2E_TICKETS": str(
            int(
                any(
                    "real-ticket" in arg
                    or "real-qa03" in arg
                    or "real-report" in arg
                    or "real-monitoring" in arg
                    or "real-work" in arg
                    or "real-automation" in arg
                    or "real-background" in arg
                    or "real-assets" in arg
                    or "real-knowledge" in arg
                    or "real-assistant" in arg
                    for arg in sys.argv[1:]
                )
            )
        ),
        "ITOH_AUTH_MODE": "real",
        "ITOH_INT06_FIXTURE": str(
            int(
                any(
                    "real-report" in arg or "real-monitoring" in arg
                    for arg in sys.argv[1:]
                )
            )
        ),
        "ITOH_REAL_E2E_KNOWLEDGE": str(
            int(
                any(
                    "real-knowledge" in arg or "real-assistant" in arg
                    for arg in sys.argv[1:]
                )
            )
        ),
        "ITOH_BACKEND_ORIGIN": BACKEND_ORIGIN,
        "PLAYWRIGHT_BASE_URL": FRONTEND_ORIGIN,
    }
    attachment_directory = TemporaryDirectory(prefix="itoh-int02-")
    if env["ITOH_REAL_E2E_TICKETS"] == "1":
        env["ITOH_REAL_E2E_ATTACHMENTS"] = attachment_directory.name
    worker = subprocess.Popen([sys.executable, __file__, "serve"], cwd=BACKEND, env=env)
    try:
        for _ in range(200):
            try:
                with urllib.request.urlopen(
                    BACKEND_ORIGIN + "/api/v1/auth/csrf?purpose=login", timeout=1
                ) as response:
                    if response.status == 200:
                        break
            except OSError:
                if worker.poll() is not None:
                    raise RuntimeError("Native test API exited before readiness")
                time.sleep(0.1)
        else:
            raise RuntimeError("Native test API did not become ready")
        result = subprocess.run(
            [
                "pnpm.cmd" if os.name == "nt" else "pnpm",
                "exec",
                "playwright",
                "test",
                *(sys.argv[1:] or ["e2e/real-auth.spec.ts"]),
            ],
            cwd=Path(os.environ.get("ITOH_REAL_E2E_FRONTEND", BACKEND.parent / "frontend")),
            env=env,
            check=False,
        ).returncode
        if env.get("ITOH_INT05_PROVIDER_FIXTURE") == "1":
            import json

            from app.modules.automation.budget import ProviderReservation

            evidence_db = Database(
                create_database_engine(
                    make_url(env["ITOH_TEST_DATABASE_URL"]).update_query_dict(
                        {"options": "-csearch_path=" + schema}
                    )
                )
            )
            with evidence_db.session() as session:
                rows = list(
                    session.scalars(
                        select(ProviderReservation).order_by(
                            ProviderReservation.created_at
                        )
                    )
                )
                evidence = {
                    "provider": "controlled synthetic transport; no external calls",
                    "browser_exit_code": result,
                    "receipts": [
                        {
                            key: getattr(row, key)
                            for key in (
                                "model_id",
                                "operation",
                                "state",
                                "reserved_tokens",
                                "measured_input",
                                "measured_output",
                                "cost_microusd",
                            )
                        }
                        for row in rows
                    ],
                }
            evidence_db.engine.dispose()
            target = Path(os.environ.get(
                "ITOH_REAL_E2E_RECEIPTS",
                str(BACKEND.parents[1]
                    / "docs/implementation/evidence/INT-05.03/provider-receipts.json"),
            ))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        return result
    finally:
        worker.terminate()
        worker.wait(timeout=10)
        with control.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        control.dispose()
        attachment_directory.cleanup()


def automation_evidence(
    ticket_id: UUID, policy_id: UUID, *, expires_hours: int = 1
) -> None:
    """Controlled persisted setup for UI checks; never available as an application API."""
    import json

    from app.infrastructure.events import Actor, Target, enqueue_event
    from app.infrastructure.models import OutboxDelivery
    from app.modules.automation.policies import AutomationPolicy
    from app.modules.automation.proposals import (
        ExceptionSnapshot,
        Impact,
        VersionReference,
        store_exception_snapshot,
    )
    from app.modules.tickets.models import Ticket
    from app.modules.work_management.feasibility import propose_allocation
    from app.modules.work_management.models import PlanVersion, WorkTask
    from app.modules.workforce.models import WorkforceSkills

    assert os.environ["ITOH_REAL_E2E_SCHEMA"].startswith("int01_")
    assert 1 <= expires_hours <= 24
    db = database()
    now = datetime.now(UTC)
    with db.transaction() as session:
        ticket = session.get_one(Ticket, ticket_id)
        policy = session.get_one(AutomationPolicy, policy_id)
        plan = session.scalars(
            select(PlanVersion).where(
                PlanVersion.ticket_id == ticket_id, PlanVersion.state == "Effective"
            )
        ).one()
        task = session.scalars(
            select(WorkTask).where(WorkTask.plan_version_id == plan.id)
        ).one()
        person = session.scalars(
            select(Account).where(Account.email == "technician@integration.invalid")
        ).one()
        workforce = session.get_one(WorkforceSkills, person.id)
        candidate = propose_allocation(session, task, person, "general", now)
        reference = VersionReference
        proposal = store_exception_snapshot(
            session,
            ExceptionSnapshot(
                ticket=reference(id=ticket.id, version=ticket.version),
                plan=reference(id=plan.id, version=plan.version),
                task=reference(id=task.id, version=task.version),
                policy=reference(id=policy.id, version=policy.version),
                workforce=(reference(id=person.id, version=workforce.version),),
                sources=(reference(id=ticket.id, version=ticket.version),),
                before=Impact(
                    assignee_id=task.assignee_id,
                    team_id=task.team_id,
                    minutes=task.remaining_minutes,
                ),
                proposed=Impact(
                    assignee_id=person.id,
                    team_id=task.team_id,
                    minutes=task.remaining_minutes,
                ),
                proposed_slots=tuple(candidate.allocations),
                reason="assignment",
                impact_summary="Synthetic approval UI evidence",
            ),
            now + timedelta(hours=expires_hours),
        )
        event_id = enqueue_event(
            session,
            actor=Actor("user", policy.grantor_id),
            target=Target("ticket", ticket.id),
            event_type="ticket.priority_changed",
            schema_version=1,
            aggregate_version=ticket.version,
            correlation_id=uuid4(),
            handlers=("automation.affected_work",),
            clock=lambda: now,
        )
        session.flush()
        delivery = session.scalars(
            select(OutboxDelivery).where(OutboxDelivery.event_id == event_id)
        ).one()
        delivery.attempt = 5
        delivery.dead_at = now
        delivery.failure_code = "broker_unavailable"
        result = {"approval_id": str(proposal.id), "run_id": str(delivery.id)}
    print(json.dumps(result))


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        serve()
    elif sys.argv[1:2] == ["expire"]:
        expire(sys.argv[2])
    elif sys.argv[1:] == ["deliver-notifications"]:
        from test_notifications import drain

        drain(database(), datetime.now(UTC))
    elif sys.argv[1:2] == ["automation-evidence"]:
        automation_evidence(UUID(sys.argv[2]), UUID(sys.argv[3]))
    else:
        raise SystemExit(run())
