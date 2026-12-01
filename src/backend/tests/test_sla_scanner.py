from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from os import getenv
from time import sleep
from uuid import UUID, uuid4

import pytest
from celery import Celery
from celery.contrib.testing.worker import start_worker
from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.sla.scanner import SLAIntent, scan_freshness, scan_sla
from app.modules.tickets.models import Ticket
from app.workers.sla import TASK_NAME, bind_sla_scan


@pytest.mark.parametrize("use_broker", [False, True], ids=["parallel", "redis"])
def test_sla_projection_and_delayed_scan(database: Database, use_broker: bool) -> None:
    category, _ = prepare_catalog(database)
    instant = datetime(2026, 12, 1, tzinfo=UTC)

    def clock() -> datetime:
        return instant

    app = create_app(AuthService(database, clock=clock), SETTINGS)
    requester, manager, admin = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, headers = actor(database, requester, "REQUESTER")
    manager_id, _ = actor(database, manager, "IT_MANAGER")
    actor(database, admin, "ADMIN")
    response = command(requester, "/api/v1/tickets", headers, ticket_payload(category))
    assert response.status_code == 201, response.text
    ticket_id = UUID(response.json()["id"])
    detail = f"/api/v1/tickets/{ticket_id}"
    budget = response.json()["sla"]["response"]["budget_seconds"]
    started = instant

    scan_sla(database, clock)
    assert scan_freshness(database, instant)["sla_scan_delayed"] is False
    instant += timedelta(seconds=(budget * 80 + 99) // 100)
    assert requester.get(detail).json()["sla"]["response"]["label"] == "at_risk"
    assert scan_freshness(database, instant)["sla_scan_delayed"] is True
    if not use_broker:
        scan_sla(database, clock)
        scan_sla(database, clock)
    instant = started + timedelta(seconds=budget + 180)

    if use_broker:
        redis_url = getenv("ITOH_TEST_REDIS_URL")
        if not redis_url:
            pytest.skip("Set ITOH_TEST_REDIS_URL to isolated Redis.")
        with Celery("sla-unavailable", broker="redis://127.0.0.1:1/0") as unavailable:
            unavailable.conf.broker_transport_options = {"max_retries": 0}
            bind_sla_scan(unavailable, database, clock)
            with pytest.raises(OperationalError):
                unavailable.send_task(TASK_NAME, queue="sla", retry=False)
        assert scan_freshness(database, instant)["sla_scan_delayed"] is True
        with Celery("sla-recovered", broker=redis_url) as recovered:
            recovered.conf.broker_transport_options = {
                "global_keyprefix": f"sla-{uuid4()}:"
            }
            bind_sla_scan(recovered, database, clock)
            schedule = recovered.conf.beat_schedule["sla-periodic-scan"]
            with start_worker(recovered, perform_ping_check=False, queues=["sla"]):
                recovered.send_task(
                    schedule["task"], **schedule["options"], retry=False
                )
                for _ in range(60):
                    if scan_freshness(database, instant)["sla_scan_age_seconds"] == 0:
                        break
                    sleep(0.1)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: scan_sla(database, clock), range(2)))
    assert scan_freshness(database, instant)["sla_scan_age_seconds"] == 0
    result = requester.get(detail).json()["sla"]
    assert result["response"]["label"] == "breached"
    assert result["response"]["elapsed_seconds"] == budget + 180
    assert result["breach_history"][0]["clock_type"] == "response"
    with database.transaction() as db:
        records = list(
            db.scalars(
                select(SLAIntent)
                .where(
                    SLAIntent.ticket_id == ticket_id, SLAIntent.clock_type == "response"
                )
                .order_by(SLAIntent.threshold)
            )
        )
        expected = [100] if use_broker else [80, 100]
        assert [(row.threshold, row.recipient_id) for row in records] == [
            (threshold, manager_id) for threshold in expected
        ]
        assert records[-1].crossed_at == started + timedelta(seconds=budget)
        assert records[-1].detected_at == instant
        ticket = db.get_one(Ticket, ticket_id)
        ticket.resolution_paused = True
        ticket.resolution_used_seconds = 42
    instant += timedelta(hours=1)
    assert requester.get(detail).json()["sla"]["resolution"]["label"] == "paused"
    assert requester.get(detail).json()["sla"]["resolution"]["elapsed_seconds"] == 42
