"""Real PostgreSQL release transitions and failure isolation, not mock SQL guarantees."""

import json
import os
import subprocess
import sys
import sysconfig
import venv
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text

from app.infrastructure.database import Database
from app.main import create_app
from app.migrate import LOCK, MigrationBusy, migrate_release
from app.modules.auth.http import AuthSettings
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.organization.models import Department

SHA = "a" * 40
HEAD = "0049_ticket_order"
PRIOR = "0048_assignment_refusal"


def upgrade_prior(database: Database) -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, PRIOR)


def test_fresh_release_and_idempotent_second_run(empty_database: Database) -> None:
    receipt = migrate_release(empty_database.engine, SHA)
    assert receipt["before"] is None and receipt["after"] == HEAD
    assert receipt["artifact_sha"] == SHA
    assert migrate_release(empty_database.engine, SHA)["before"] == HEAD


def test_prior_data_and_api_survive_upgrade(empty_database: Database) -> None:
    upgrade_prior(empty_database)
    department, account = uuid4(), uuid4()
    with empty_database.transaction() as db:
        db.add(Department(id=department, name="QA release", code="qa-release",
                          name_key="qa release", active=True, version=1))
        db.flush()
        db.add(Account(id=account, email="release@demo.invalid", display_name="Release",
                       role="REQUESTER", active=True, version=1, department_id=department))
    settings = AuthSettings(frozenset({"http://testserver"}), secure_cookies=False)
    client = TestClient(create_app(AuthService(empty_database), settings))
    assert client.get("/api/v1/auth/csrf?purpose=login").status_code == 200
    receipt = migrate_release(empty_database.engine, SHA)
    assert receipt["before"] == PRIOR and receipt["after"] == HEAD
    assert "ix_ticket_order" in {
        idx["name"] for idx in inspect(empty_database.engine).get_indexes("ticket")
    }
    assert client.get("/api/v1/auth/csrf?purpose=login").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    with empty_database.session() as db:
        saved = db.scalar(select(Account).where(Account.id == account))
        assert saved and saved.email == "release@demo.invalid"
    from app.infrastructure.clock import utc_now
    from app.workers.registry import delivery_consumers
    consumers = delivery_consumers(empty_database, utc_now)
    assert consumers  # Current worker registry binds against the upgraded schema.
    from celery import Celery

    from app.workers.sla import TASK_NAME, bind_sla_scan
    worker = Celery("qa-release-compatibility")
    bind_sla_scan(worker, empty_database, utc_now)
    result = worker.tasks[TASK_NAME].apply()
    assert result.successful()  # Execute the actual SLA/notification task after upgrade.


def test_only_one_runner_can_migrate(empty_database: Database) -> None:
    with empty_database.engine.connect() as holder:
        holder.execute(text(f"SELECT pg_advisory_lock({LOCK})"))
        try:
            with pytest.raises(MigrationBusy):
                migrate_release(empty_database.engine, SHA)
            assert not inspect(empty_database.engine).has_table("alembic_version")
        finally:
            holder.execute(text(f"SELECT pg_advisory_unlock({LOCK})"))
            holder.commit()
    assert migrate_release(empty_database.engine, SHA)["after"] == HEAD


def test_operator_cli_records_version_and_safe_failure(empty_database: Database) -> None:
    env = {**os.environ, "ITOH_DATABASE_DSN":
           empty_database.engine.url.render_as_string(hide_password=False)}
    argv = [sys.executable, "-m", "app.migrate", "--artifact-sha"]
    success = subprocess.run(argv + [SHA], env=env, capture_output=True, text=True, check=False)
    assert success.returncode == 0, success.stderr
    receipt = json.loads(success.stdout)
    assert receipt["artifact_sha"] == SHA and receipt["after"] == HEAD
    assert receipt["before"] is None and receipt["started_at"] <= receipt["ended_at"]
    failed = subprocess.run(argv + ["invalid"], env=env, capture_output=True, text=True, check=False)
    assert failed.returncode == 1 and "keep traffic/workers stopped" in failed.stderr
    assert "postgresql" not in failed.stderr and "local-development-only" not in failed.stderr


def test_installed_wheel_migrates_without_source_checkout(
    empty_database: Database, tmp_path: Path
) -> None:
    """A successful wheel build alone must not hide missing Alembic resources."""
    backend = Path(__file__).resolve().parents[1]
    distribution = tmp_path / "dist"
    distribution.mkdir()
    built = subprocess.run(
        [sys.executable, "-c", ("from hatchling.build import build_wheel; "
         f"build_wheel({str(distribution)!r})")],
        cwd=backend, capture_output=True, text=True, check=False,
    )
    assert built.returncode == 0, built.stderr
    wheel = next(distribution.glob("*.whl"))
    environment = tmp_path / "installed"
    venv.EnvBuilder(system_site_packages=True).create(environment)
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # Reuse frozen runtime dependencies, not the editable application or checkout.
    # A plain path entry does not execute the source environment's editable .pth hooks.
    installed_site = environment / (
        "Lib/site-packages" if os.name == "nt" else
        f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
    )
    (installed_site / "frozen-dependencies.pth").write_text(
        sysconfig.get_path("purelib") + "\n", encoding="utf-8"
    )
    installed = subprocess.run(
        ["uv", "pip", "install", "--python", str(python), "--no-deps",
         "--reinstall", str(wheel)],
        capture_output=True, text=True, check=False,
    )
    assert installed.returncode == 0, installed.stderr
    env = {**os.environ, "ITOH_DATABASE_DSN":
           empty_database.engine.url.render_as_string(hide_password=False)}
    env.pop("PYTHONPATH", None)
    result = subprocess.run(
        [str(python), "-m", "app.migrate", "--artifact-sha", SHA],
        cwd=tmp_path, env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["after"] == HEAD
    location = subprocess.run(
        [str(python), "-c", "import app; print(app.__file__)"],
        cwd=tmp_path, env=env, capture_output=True, text=True, check=False,
    )
    assert str(environment).lower() in location.stdout.lower()


def test_failed_ddl_rolls_back_before_forward_retry(
    empty_database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    upgrade_prior(empty_database)

    def fail(config: Config, revision: str) -> None:
        config.attributes["connection"].execute(text("CREATE TABLE qa_partial(id int)"))
        raise RuntimeError("Synthetic migration failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr(command, "upgrade", fail)
        with pytest.raises(RuntimeError, match="Synthetic"):
            migrate_release(empty_database.engine, SHA)
    assert not inspect(empty_database.engine).has_table("qa_partial")
    with empty_database.engine.connect() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == PRIOR
    # Only a verified clean rollback permits the reviewed forward retry.
    assert migrate_release(empty_database.engine, SHA)["after"] == HEAD
