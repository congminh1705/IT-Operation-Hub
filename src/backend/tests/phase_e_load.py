"""Explicitly run pytest -s tests/phase_e_load.py on a disposable database."""

import json
import os
import socket
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any
from unittest.mock import patch
from urllib.request import ProxyHandler, Request, build_opener
from uuid import UUID, uuid4

import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, insert, inspect
from test_management_reports import NOW, REPORTS
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember
from app.modules.tickets.models import Ticket


def test_report_load(database: Database) -> None:
    size = int(os.environ.get("ITOH_LOAD_TICKETS", "10000"))
    assert size in (10000, 100000)

    category, team = prepare_catalog(database)
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    admin, owner = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    actor(database, admin, "ADMIN")
    _, headers = actor(database, owner, "REQUESTER")
    identifier = UUID(create_ticket(owner, headers, category, "Queue benchmark")["id"])
    with database.transaction() as db:
        seed = db.get_one(Ticket, identifier)
        values = {c.name: getattr(seed, c.name) for c in Ticket.__table__.columns}
        for start in range(1, size, 1000):
            db.execute(
                insert(Ticket),
                [
                    dict(values, id=uuid4(), code=f"BENCH-{i:06d}")
                    for i in range(start, min(start + 1000, size))
                ],
            )
        db.connection().exec_driver_sql("ANALYZE ticket")
    statements: list[tuple[str, Any]] = []

    def capture(
        conn: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        many: bool,
    ) -> None:
        if "FROM ticket" in statement and "count(ticket.id)" in statement:
            statements.append((statement, parameters))

    def read(index: int) -> float:
        started = perf_counter()
        response = admin.get(
            REPORTS,
            params={"metric_id": "MET01", "page": 1 + index % 10, "page_size": 20},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == size and len(data["items"]) == 20
        return (perf_counter() - started) * 1000

    event.listen(database.engine, "before_cursor_execute", capture)
    try:
        read(0)
    finally:
        event.remove(database.engine, "before_cursor_execute", capture)
    assert len(statements) == 1
    sql, params = statements[0]
    with database.transaction() as session:
        conn = session.connection()
        # Roll back the temporary drop before measuring HTTP concurrency.
        for indexed in (True, False):
            if not indexed:
                config = Config(
                    str(Path(__file__).resolve().parents[1] / "alembic.ini")
                )
                config.attributes["connection"] = conn
                command.downgrade(config, "0048_assignment_refusal")
                assert "ix_ticket_order" not in {
                    idx["name"] for idx in inspect(conn).get_indexes("ticket")
                }
            plans = [
                conn.exec_driver_sql(
                    "EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + sql, params
                ).scalar_one()[0]
                for _ in range(5)
            ]
            print(
                "index",
                indexed,
                "median_ms",
                median(plan["Execution Time"] for plan in plans),
                "buffers",
                plans[-1]["Plan"]["Shared Hit Blocks"],
                "used",
                "ix_ticket_order" in str(plans[-1]),
            )
        session.rollback()
    assert "ix_ticket_order" in {
        idx["name"] for idx in inspect(database.engine).get_indexes("ticket")
    }
    for workers in (5, 50):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            durations = sorted(pool.map(read, range(100)))
        print(
            "workers",
            workers,
            "requests",
            len(durations),
            "median_ms",
            round(median(durations), 1),
            "p95_ms",
            round(durations[94], 1),
        )

    mixed_load(app, database, UUID(team), size, category, identifier)


def mixed_load(
    app: FastAPI,
    database: Database,
    team: UUID,
    size: int,
    category: str,
    identifier: UUID,
) -> None:
    """Exercise independent authenticated sessions over real loopback HTTP."""
    roles = {
        "ADMIN": ["reports?metric_id=MET01", "reports?metric_id=MET06", "tickets"],
        "TECHNICIAN": ["dashboards/technician", "tickets", "notifications"],
        "REQUESTER": ["dashboards/requester", "tickets", "notifications"],
        "IT_MANAGER": ["reports?metric_id=MET02", "reports?metric_id=MET03", "tickets"],
    }
    clients = []
    for i in range(50):
        role = list(roles)[i % len(roles)]
        with TestClient(app, base_url=ORIGIN) as client:
            account, headers = actor(database, client, role)
            if role == "TECHNICIAN":
                with database.transaction() as db:
                    db.add(TeamMember(team_id=team, account_id=account, active=True))
            clients.append((role, client.cookies[SETTINGS.session_cookie], headers))
    barrier = threading.Barrier(len(clients))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
        thread = threading.Thread(
            target=lambda: server.run(sockets=[listener]), daemon=True
        )
        thread.start()

        def journey(index: int) -> list[tuple[str, float]]:
            role, token, _ = clients[index]
            opener = build_opener(ProxyHandler({}))
            rows = []
            barrier.wait(timeout=30)
            for step in range(6):
                operation = roles[role][(step + index) % 3]
                request = Request(
                    f"http://127.0.0.1:{port}/api/v1/{operation}",
                    headers={"Cookie": f"{SETTINGS.session_cookie}={token}"},
                )
                start = perf_counter()
                with opener.open(request, timeout=90) as response:
                    assert response.status == 200 and response.headers["x-request-id"]
                    data = json.load(response)
                rows.append((operation, (perf_counter() - start) * 1000))
                if operation == "dashboards/technician":
                    assert data["unclaimed_tickets"]["total"] == size
                if operation == "reports?metric_id=MET01":
                    assert data["total"] == size
            return rows

        def mutations(index: int) -> tuple[str, float]:
            role, token, headers = clients[index]
            opener = build_opener(ProxyHandler({}))
            path = "tickets"
            data: dict[str, str] | None = None
            label = "read"
            if role == "REQUESTER":
                data = ticket_payload(category)
                label = "create"
            elif role == "ADMIN":
                path += f"/{identifier}/comments"
                label = "comment"
                data = {
                    "visibility": "PUBLIC",
                    "content": f"Parallel synthetic update {index}",
                }
            key = str(uuid4())
            request = Request(
                f"http://127.0.0.1:{port}/api/v1/{path}",
                data=json.dumps(data).encode() if data else None,
                headers={
                    **headers,
                    "Cookie": f"{SETTINGS.session_cookie}={token}",
                    "Content-Type": "application/json",
                    "Idempotency-Key": key,
                },
            )
            barrier.wait(timeout=30)
            start = perf_counter()
            with opener.open(request, timeout=90) as response:
                assert response.status == (201 if data else 200)
                response.read()
            elapsed = (perf_counter() - start) * 1000
            if data:
                with opener.open(request, timeout=90) as replay:
                    assert replay.status == 201
                    replay.read()
            return label, elapsed

        pool_times: list[float] = []
        sql_times: list[float] = []
        connect = database.engine.pool.connect

        def timed_connect() -> Any:
            start = perf_counter()
            try:
                return connect()
            finally:
                pool_times.append((perf_counter() - start) * 1000)

        def before(
            conn: Any, cursor: Any, statement: Any, params: Any, ctx: Any, many: bool
        ) -> None:
            ctx.phase_e_start = perf_counter()

        def after(
            conn: Any, cursor: Any, statement: Any, params: Any, ctx: Any, many: bool
        ) -> None:
            sql_times.append((perf_counter() - ctx.phase_e_start) * 1000)

        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            timings: dict[str, list[float]] = defaultdict(list)
            event.listen(database.engine, "before_cursor_execute", before)
            event.listen(database.engine, "after_cursor_execute", after)
            try:
                with (
                    patch.object(database.engine.pool, "connect", timed_connect),
                    ThreadPoolExecutor(max_workers=len(clients)) as pool,
                ):
                    for batch in pool.map(journey, range(len(clients))):
                        for name, duration in batch:
                            timings[name].append(duration)
            finally:
                event.remove(database.engine, "before_cursor_execute", before)
                event.remove(database.engine, "after_cursor_execute", after)
            timings["pool_acquire_including_ping"] = pool_times
            timings["sql_cursor"] = sql_times
            with ThreadPoolExecutor(max_workers=len(clients)) as pool:
                for name, duration in pool.map(mutations, range(len(clients))):
                    timings["mixed_" + name].append(duration)
            from sqlalchemy import func, select

            from app.modules.tickets.models import TicketComment

            with database.session() as db:
                assert db.scalar(select(func.count(Ticket.id))) == size + len(
                    timings["mixed_create"]
                )
                assert db.scalar(
                    select(func.count())
                    .select_from(TicketComment)
                    .where(TicketComment.ticket_id == identifier)
                ) == len(timings["mixed_comment"])
            for name, values in sorted(timings.items()):
                print(
                    size,
                    name,
                    len(values),
                    "p95_ms",
                    round(sorted(values)[ceil(0.95 * len(values)) - 1], 1),
                )
        finally:
            server.should_exit = True
            thread.join(timeout=20)
            assert not thread.is_alive()
