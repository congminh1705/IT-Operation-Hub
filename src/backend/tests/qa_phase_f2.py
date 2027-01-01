"""Explicit browser acceptance using only isolated PostgreSQL fixtures."""

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import test_assistant_task_actions as fixture
from test_organization import ORIGIN

from app.infrastructure.database import Database
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import WorkTask


def test_browser(database: Database) -> None:
    day = (datetime.now(UTC) + timedelta(days=2)).date().isoformat()
    data = fixture.prepare_work(database, day, extra_capacity=True)
    with database.transaction() as db:
        ticket = db.get_one(Ticket, data["tid"])
        ticket.created_at -= timedelta(days=7)
        ticket.resolution_started_at -= timedelta(days=7)
    assert data["ready"](2).status_code == 200
    for role in ["tech", "admin"]:
        client = data[role]
        with subprocess.Popen(
            ["node", "tests/phase-f2-browser.mjs", role],
            cwd=Path(__file__).resolve().parents[2] / "frontend",
            text=True,
            encoding="utf8",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as proc:
            assert proc.stdout and proc.stdin
            for line in proc.stdout:
                req = json.loads(line)
                assert req["path"].startswith("/api/v1/")
                resp = client.request(
                    req["method"],
                    req["path"],
                    content=req["body"],
                    headers={**req["headers"], "Origin": ORIGIN},
                )
                print(role, req["method"], req["path"], resp.status_code, flush=True)
                print(
                    json.dumps({"status": resp.status_code, "body": resp.text}),
                    file=proc.stdin,
                    flush=True,
                )
            assert proc.wait(timeout=10) == 0
    with database.session() as db:
        assert db.get_one(WorkTask, UUID(str(data["task_id"]))).status == "In Progress"
        assert (
            db.get_one(WorkTask, UUID(str(data["predecessor"]))).assignee_id
            == data["tech_id"]
        )
