from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.infrastructure.models import DomainEvent
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.notifications.service import (
    Notification,
    consume_notification,
    deliver_sla,
)
from app.modules.organization.models import TeamMember
from app.modules.sla.scanner import SLAIntent, scan_sla
from app.modules.tickets.models import Ticket


@pytest.mark.parametrize("adjusted", [False, True], ids=["current", "stale-revision"])
def test_sla_current_recipient_checkpoint_and_unique_effect(
    database: Database, adjusted: bool
) -> None:
    category, team = prepare_catalog(database)
    instant = datetime.now(UTC)
    app = create_app(AuthService(database, clock=lambda: instant), SETTINGS)
    requester, manager, tech = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, rh = actor(database, requester, "REQUESTER")
    manager_id, _ = actor(database, manager, "IT_MANAGER")
    tech_id, _ = actor(database, tech, "TECHNICIAN")
    ticket = create_ticket(requester, rh, category, "SLA notification")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech_id, active=True))
        db.get_one(Ticket, UUID(ticket["id"])).assignee_id = tech_id
    instant += timedelta(seconds=ticket["sla"]["response"]["budget_seconds"])
    scan_sla(database, lambda: instant)
    with database.transaction() as db:
        record = db.get_one(Ticket, UUID(ticket["id"]))
        record.assignee_id = None
        if adjusted:
            record.adjustment_revision += 1
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: deliver_sla(database, lambda: instant), range(2)))
    deliver_sla(database, lambda: instant)
    with database.session() as db:
        notifications = list(db.scalars(select(Notification)))
        if adjusted:
            assert not notifications
        else:
            assert notifications and all(
                row.recipient_id == manager_id for row in notifications
            )
        assert all(
            row.processed_at is not None for row in db.scalars(select(SLAIntent))
        )
        count = len(notifications)
    scan_sla(database, lambda: instant)
    deliver_sla(database, lambda: instant)
    with database.session() as db:
        rows = list(db.scalars(select(Notification)))
        if adjusted:
            assert rows and all(row.source_key.split(":")[2] == "1" for row in rows)
        else:
            assert len(rows) == count


def test_assignment_stale_event_and_direct_concurrency(database: Database) -> None:
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    requester, manager, tech = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, rh = actor(database, requester, "REQUESTER")
    _, mh = actor(database, manager, "IT_MANAGER")
    tech_id, _ = actor(database, tech, "TECHNICIAN")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech_id, active=True))
    ticket = create_ticket(requester, rh, category, "Assignment")
    url = f"/api/v1/tickets/{ticket['id']}/assignment"
    response = manager.post(
        url,
        json={
            "team_id": team,
            "assignee_id": str(tech_id),
            "expectedVersion": 1,
            "reason": "Staffing change",
        },
        headers={**mh, "Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 200
    with database.session() as db:
        event_id = db.scalars(
            select(DomainEvent.id).where(DomainEvent.event_type == "ticket.assigned")
        ).one()

    def run(_: int) -> int:
        with database.transaction() as db:
            result = consume_notification(db, db.get_one(DomainEvent, event_id))
            created = result["created"]
            assert isinstance(created, int)
            return created

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(run, range(2))) == 1
    with database.transaction() as db:
        db.get_one(Ticket, UUID(ticket["id"])).assignee_id = None
    assert run(0) == 0
