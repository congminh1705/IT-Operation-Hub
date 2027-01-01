"""Regression checks against disposable PostgreSQL, with no external provider."""

import json
import logging
from datetime import timedelta
from itertools import product
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, insert, select
from test_organization import ORIGIN, SETTINGS, actor
from test_sla_pressure import NOW, reference
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.sla.queries import unfinished_pressure
from app.modules.tickets.models import Ticket
from app.modules.workforce.calendar import availability_by_account


def test_sla_database_matches_projection(
    database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    client = TestClient(app, base_url=ORIGIN)
    _, headers = actor(database, client, "REQUESTER")
    with caplog.at_level(logging.INFO, logger="uvicorn.error.itoh"):
        identifier = UUID(
            create_ticket(client, headers, category, "Clock coverage")["id"]
        )
        response = client.get("/api/v1/reports?metric_id=MET01")
    assert response.status_code == 403
    assert response.json()["request_id"] == response.headers["x-request-id"]
    manager = TestClient(app, base_url=ORIGIN)
    actor(database, manager, "ADMIN")
    invalid = manager.get(
        "/api/v1/assistant/report-facts?metric_id=MET17&assignee=unassigned"
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "INVALID_REPORT_FILTER"
    assert invalid.json()["request_id"] == invalid.headers["x-request-id"]
    records = [
        json.loads(r.message) for r in caplog.records if r.name == "uvicorn.error.itoh"
    ]
    staged = next(r for r in records if r["event"] == "outbox_staged")
    assert any(
        r["event"] == "http_request"
        and r["request_id"] == staged["request_id"]
        and r["db_queries"] > 0
        and r["db_ms"] >= 0
        for r in records
    )
    technician, _ = actor(database, TestClient(app, base_url=ORIGIN), "TECHNICIAN")
    with database.transaction() as db:
        seed = db.get_one(Ticket, identifier)
        values = {c.name: getattr(seed, c.name) for c in Ticket.__table__.columns}
        rows: list[dict[str, object]] = []
        for age, paused, responded, pending in product(
            (-1, 0, 79, 80, 81, 100, 101, 159, 160, 161, 200, 201),
            (True, False),
            (True, False),
            (True, False),
        ):
            started = NOW - timedelta(seconds=age, microseconds=999999)
            rows.append(
                dict(
                    values,
                    id=uuid4(),
                    code=f"CLOCK-{len(rows)}",
                    assignee_id=technician,
                    status="Pending" if pending else "Open",
                    created_at=started,
                    first_response_at=NOW if responded else None,
                    resolution_started_at=started,
                    resolution_paused=paused,
                    resolution_used_seconds=81 if paused else 0,
                    sla_snapshot={
                        f"P{i}": {"response_seconds": 101, "resolution_seconds": 201}
                        for i in range(1, 5)
                    },
                )
            )
        db.execute(insert(Ticket), rows)
        projected = db.execute(select(Ticket, unfinished_pressure(NOW)))
        for ticket, level in projected:
            assert level == reference(ticket)


def test_calendar_query_budget(database: Database) -> None:
    calls = []

    def capture(*args: object) -> None:
        calls.append(1)

    event.listen(database.engine, "before_cursor_execute", capture)
    try:
        with database.session() as db:
            availability = availability_by_account(
                db, {uuid4(): 1 for _ in range(50)}, NOW.date(), NOW.date()
            )
            assert len(availability) == 50
            assert len(calls) == 2
    finally:
        event.remove(database.engine, "before_cursor_execute", capture)


def test_report_query_counts_do_not_grow_per_ticket(database: Database) -> None:
    from app.modules.reports.coordination import CoordinationMetric
    from app.modules.reports.tickets import ReportMetric
    from app.modules.work_management.models import WorkPlan

    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    admin, owner = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    actor(database, admin, "ADMIN")
    _, headers = actor(database, owner, "REQUESTER")
    identifier = UUID(
        create_ticket(owner, headers, category, "Report count fixture")["id"]
    )
    paths = [f"/api/v1/reports?metric_id={metric.value}" for metric in ReportMetric]
    paths.extend(
        f"/api/v1/reports/coordination?metric_id={metric.value}"
        for metric in CoordinationMetric
    )
    paths.append("/api/v1/reports/usage")

    def measure() -> dict[str, int]:
        counts = {}
        statements = []

        def record(*args: object) -> None:
            statements.append(1)

        event.listen(database.engine, "before_cursor_execute", record)
        try:
            for path in paths:
                statements.clear()
                response = admin.get(path)
                assert response.status_code == 200, (path, response.status_code)
                counts[path] = len(statements)
        finally:
            event.remove(database.engine, "before_cursor_execute", record)
        return counts

    with database.transaction() as db:
        db.add(WorkPlan(id=uuid4(), ticket_id=identifier))
    baseline = measure()
    with database.transaction() as db:
        seed = db.get_one(Ticket, identifier)
        values = {c.name: getattr(seed, c.name) for c in Ticket.__table__.columns}
        db.execute(
            insert(Ticket),
            [dict(values, id=uuid4(), code=f"COUNT-{i}") for i in range(99)],
        )
    with database.transaction() as db:
        for ticket_id in db.scalars(select(Ticket.id).where(Ticket.id != identifier)):
            db.add(WorkPlan(id=uuid4(), ticket_id=ticket_id))
    assert measure() == baseline
