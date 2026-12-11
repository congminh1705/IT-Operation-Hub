"""Explicit local benchmark, not a production SLO or a default pytest timing test.

Run from src/backend with disposable ITOH_TEST_DATABASE_URL/ITOH_TEST_REDIS_URL.
Creates and drops its own schema; never consumes the deployment's Redis queue.
"""

import json
import math
import os
import platform
import socket
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

import uvicorn
from celery import Celery
from celery.beat import Service
from celery.contrib.testing.worker import start_worker
from conftest import migrate_database
from fastapi.testclient import TestClient
from sqlalchemy import make_url, select
from sqlalchemy.schema import CreateSchema, DropSchema
from test_organization import ORIGIN, SETTINGS, actor
from test_planning_inventory import CREATE
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_lifecycle import command

from app.infrastructure.database import Database, create_database_engine
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.sla.scanner import (
    SCAN_INTERVAL,
    SLAIntent,
    SLAScanState,
    scan_freshness,
    scan_sla,
)
from app.modules.tickets.models import Ticket


def summary(values: list[float]) -> dict[str, float | int]:
    ordered = sorted(values)
    assert ordered
    return {
        "n": len(ordered),
        "min_ms": round(ordered[0], 3),
        "p50_ms": round(ordered[math.ceil(len(ordered) * 0.5) - 1], 3),
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 3),
        "max_ms": round(ordered[-1], 3),
    }


def measure(database: Database) -> dict[str, Any]:
    category, team = prepare_catalog(database)
    application = create_app(AuthService(database), SETTINGS)
    clients = [TestClient(application, base_url=ORIGIN) for _ in range(20)]
    roles = ["ADMIN", "IT_MANAGER", "TECHNICIAN", "TECHNICIAN"] + ["REQUESTER"] * 16
    sessions = [
        actor(database, client, role)
        for client, role in zip(clients, roles, strict=True)
    ]
    for client, (_, headers) in zip(clients, sessions, strict=True):
        for _ in range(3):
            response = command(
                client, "/api/v1/tickets", headers, ticket_payload(category)
            )
            assert response.status_code == 201, response.text
    admin, admin_headers = clients[0], sessions[0][1]
    for i in range(30):
        response = command(
            admin,
            CREATE,
            admin_headers,
            {
                "team_id": team,
                "code": f"QA03-{i}",
                "serial": f"QA03-serial-{i}",
                "asset_type": "laptop",
                "state": "In Stock",
                "source_ref": "qa03-synthetic",
                "source_version": 1,
            },
        )
        assert response.status_code == 201, response.text
    assert admin.get("/api/v1/tickets").json()["total"] == 60
    assert admin.get("/api/v1/assets").json()["total"] == 30

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(application, log_level="error", access_log=False)
    )
    thread = threading.Thread(
        target=lambda: server.run(sockets=[listener]), daemon=True
    )
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    barrier = threading.Barrier(20)

    def journey(index: int) -> list[dict[str, Any]]:
        client = clients[index]
        headers = sessions[index][1]
        token = client.cookies.get(SETTINGS.session_cookie)
        native_headers = {**headers, "Cookie": f"{SETTINGS.session_cookie}={token}"}
        rows = []
        barrier.wait(timeout=10)
        for operation in [
            "tickets",
            "assets",
            "tickets",
            "assets",
            "tickets",
            "write",
            "write",
        ]:
            write = operation == "write"
            path = (
                "/api/v1/tickets"
                if write
                else f"/api/v1/{operation}?page=1&page_size=20"
            )
            data = json.dumps(ticket_payload(category)).encode() if write else None
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}",
                data=data,
                headers={
                    **native_headers,
                    "Idempotency-Key": str(uuid4()),
                    "Content-Type": "application/json",
                },
                method="POST" if write else "GET",
            )
            started = time.perf_counter()
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.load(response)
                status = response.status
            elapsed = (time.perf_counter() - started) * 1000
            assert status == (201 if write else 200)
            if not write:
                assert payload["page_size"] == 20
                assert len(payload["items"]) <= 20
            rows.append(
                {
                    "user_index": index,
                    "operation": operation,
                    "status": status,
                    "elapsed_ms": elapsed,
                }
            )
        return rows

    try:
        started_at = datetime.now(UTC)
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=20) as pool:
            samples = [
                sample for group in pool.map(journey, range(20)) for sample in group
            ]
        duration = time.perf_counter() - started
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
    assert admin.get("/api/v1/tickets").json()["total"] == 100
    results: dict[str, Any] = {
        "environment": {
            "os": platform.platform(),
            "python": sys.version.split()[0],
            "cpu": platform.processor(),
            "logical_cpus": os.cpu_count(),
            "transport": "actual loopback HTTP/uvicorn -> PostgreSQL,20 native validated sessions;fixture login excluded;no AI",
            "db": "existing disposable PostgreSQL55433",
            "redis": "existing test Redis,isolated random global_keyprefix",
        },
        "workload": {
            "users": 20,
            "roles": roles,
            "initial_tickets": 60,
            "final_tickets": 100,
            "assets": 30,
            "concurrency": 20,
            "read_samples": 100,
            "write_samples": 40,
            "duration_seconds": duration,
            "started_at": started_at.isoformat(),
            "ended_at": datetime.now(UTC).isoformat(),
            "percentile": "nearest-rank",
            "seed_excluded": True,
            "cache": "API/database warm after seeding,no artificial network latency",
        },
        "samples": samples,
        "read": summary(
            [s["elapsed_ms"] for s in samples if s["operation"] != "write"]
        ),
        "write": summary(
            [s["elapsed_ms"] for s in samples if s["operation"] == "write"]
        ),
    }
    results["by_endpoint"] = {
        name: summary([s["elapsed_ms"] for s in samples if s["operation"] == name])
        for name in ("tickets", "assets", "write")
    }
    results["provisional_targets"] = {
        "read_p95_ms": 2000,
        "write_p95_ms": 3000,
        "production_SLO": False,
    }

    # Controlled persisted due ticket and stale scan state, not a simulated worker.
    with database.transaction() as db:
        due = db.scalars(select(Ticket).order_by(Ticket.id)).first()
        assert due is not None
        budget = due.sla_snapshot[due.priority]["response_seconds"]
        due.created_at = datetime.now(UTC) - timedelta(seconds=budget + 5)
        db.merge(
            SLAScanState(
                id=1, last_completed_at=datetime.now(UTC) - timedelta(seconds=65)
            )
        )
    results["stale_before"] = scan_freshness(database, datetime.now(UTC))
    assert results["stale_before"]["sla_scan_delayed"] is True
    queue = "qa03-" + uuid4().hex
    queue_rows: list[dict[str, Any]] = []
    periodic: list[str] = []
    condition = threading.Condition()
    with (
        Celery("qa03", broker=os.environ["ITOH_TEST_REDIS_URL"]) as celery,
        TemporaryDirectory(prefix="qa03-beat-") as beat_dir,
    ):
        celery.conf.broker_transport_options = {"global_keyprefix": queue + ":"}
        celery.conf.worker_hijack_root_logger = False

        def sweep(sent: str | None = None) -> None:
            now = datetime.now(UTC)
            started = time.perf_counter()
            scan_sla(database, lambda: datetime.now(UTC))
            row = {
                "enqueued_at": sent,
                "started_at": now.isoformat(),
                "scan_ms": (time.perf_counter() - started) * 1000,
                "queue_ms": (now - datetime.fromisoformat(sent)).total_seconds() * 1000
                if sent
                else None,
            }
            with condition:
                queue_rows.append(row)
                if sent is None:
                    periodic.append(now.isoformat())
                condition.notify_all()

        celery.task(name="qa03.sweep", ignore_result=True, shared=False)(sweep)
        celery.conf.beat_schedule = {
            "qa03-60s-sla": {
                "task": "qa03.sweep",
                "schedule": SCAN_INTERVAL,
                "options": {"queue": queue},
            }
        }
        with start_worker(
            celery, perform_ping_check=False, queues=[queue], shutdown_timeout=15
        ):
            for i in range(12):
                celery.send_task(
                    "qa03.sweep",
                    args=[datetime.now(UTC).isoformat()],
                    queue=queue,
                    retry=False,
                )

                def delivered(expected: int = i + 1) -> bool:
                    return len(queue_rows) >= expected

                with condition:
                    assert condition.wait_for(delivered, timeout=15)
            beat = Service(
                app=celery,
                schedule_filename=str(Path(beat_dir) / "schedule"),
                max_interval=1,
            )
            beat_thread = threading.Thread(target=beat.start, daemon=True)
            beat_thread.start()
            try:
                with condition:
                    assert condition.wait_for(lambda: len(periodic) >= 2, timeout=130)
            finally:
                beat.stop()
                beat_thread.join(timeout=5)
    with database.session() as db:
        intents = list(db.scalars(select(SLAIntent).where(SLAIntent.threshold == 100)))
        detection_lags = [
            (r.detected_at - r.crossed_at).total_seconds() * 1000
            for r in intents
            if r.crossed_at
        ]
    assert detection_lags
    results["queue_samples"] = queue_rows
    results["queue"] = summary(
        [r["queue_ms"] for r in queue_rows if r["queue_ms"] is not None]
    )
    results["scan"] = summary([r["scan_ms"] for r in queue_rows])
    results["sla_detection_lag"] = summary(detection_lags)
    results["periodic"] = {
        "configured_interval_seconds": 60,
        "actual_starts": periodic,
        "observed_interval_seconds": (
            datetime.fromisoformat(periodic[1]) - datetime.fromisoformat(periodic[0])
        ).total_seconds(),
        "note": "two actual Redis/beat deliveries,one interval;not an interval p95 or outage guarantee",
    }
    results["fresh_after"] = scan_freshness(database, datetime.now(UTC))
    assert results["fresh_after"]["sla_scan_delayed"] is False
    results["targets_met"] = (
        results["read"]["p95_ms"] <= 2000 and results["write"]["p95_ms"] <= 3000
    )
    for client in clients:
        client.close()
    return results


def main() -> None:
    url = os.environ["ITOH_TEST_DATABASE_URL"]
    schema = "qa03_perf_" + uuid4().hex
    control = create_database_engine(url)
    with control.begin() as connection:
        connection.execute(CreateSchema(schema))
    database = Database(
        create_database_engine(
            make_url(url).update_query_dict({"options": "-csearch_path=" + schema})
        )
    )
    try:
        migrate_database(database)
        results = measure(database)
        output = Path(
            os.environ.get(
                "ITOH_QA03_PERFORMANCE_OUTPUT",
                "../../docs/implementation/evidence/QA-03.03/performance.json",
            )
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    key: results[key]
                    for key in (
                        "read",
                        "write",
                        "queue",
                        "scan",
                        "periodic",
                        "targets_met",
                    )
                }
            )
        )
    finally:
        database.engine.dispose()
        with control.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        control.dispose()


if __name__ == "__main__":
    main()
