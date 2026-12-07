"""Run the INT-01.01 browser suite against an isolated real PostgreSQL schema."""

import os
import secrets
import subprocess
import sys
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
            int(any("real-ticket" in arg or "real-work" in arg for arg in sys.argv[1:]))
        ),
        "ITOH_AUTH_MODE": "real",
        "ITOH_BACKEND_ORIGIN": BACKEND_ORIGIN,
        "PLAYWRIGHT_BASE_URL": FRONTEND_ORIGIN,
    }
    attachment_directory = TemporaryDirectory(prefix="itoh-int02-")
    if env["ITOH_REAL_E2E_TICKETS"] == "1":
        env["ITOH_REAL_E2E_ATTACHMENTS"] = attachment_directory.name
    worker = subprocess.Popen([sys.executable, __file__, "serve"], cwd=BACKEND, env=env)
    try:
        return subprocess.run(
            [
                "pnpm.cmd" if os.name == "nt" else "pnpm",
                "exec",
                "playwright",
                "test",
                *(sys.argv[1:] or ["e2e/real-auth.spec.ts"]),
            ],
            cwd=BACKEND.parent / "frontend",
            env=env,
            check=False,
        ).returncode
    finally:
        worker.terminate()
        worker.wait(timeout=10)
        with control.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        control.dispose()
        attachment_directory.cleanup()


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        serve()
    elif sys.argv[1:2] == ["expire"]:
        expire(sys.argv[2])
    elif sys.argv[1:] == ["deliver-notifications"]:
        from test_notifications import drain

        drain(database(), datetime.now(UTC))
    else:
        raise SystemExit(run())
