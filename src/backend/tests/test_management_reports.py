from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.infrastructure.events import Actor, Target, enqueue_event
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.tickets.models import Ticket, TicketSLABreach

REPORTS = "/api/v1/reports"
NOW = datetime(2026, 12, 4, 5, tzinfo=UTC)


def event(db, actor_id, ticket_id, version, name, at):
    return enqueue_event(
        db,
        actor=Actor("user", actor_id),
        target=Target("ticket", ticket_id),
        event_type=name,
        schema_version=1,
        aggregate_version=version,
        correlation_id=uuid4(),
        handlers=("fixture.state",),
        clock=lambda: at,
    )


def test_ticket_report_populations_and_local_drilldowns(database: Database) -> None:
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    admin, manager, owner, technician = [
        TestClient(app, base_url=ORIGIN) for _ in range(4)
    ]
    admin_id, _ = actor(database, admin, "ADMIN")
    actor(database, manager, "IT_MANAGER")
    _, oh = actor(database, owner, "REQUESTER")
    tech_id, _ = actor(database, technician, "TECHNICIAN")
    assert owner.get(REPORTS, params={"metric_id": "MET01"}).status_code == 403
    assert technician.get(REPORTS, params={"metric_id": "MET01"}).status_code == 403
    assert admin.get(REPORTS, params={"metric_id": "MET99"}).status_code == 422
    assert (
        admin.get(
            REPORTS, params={"metric_id": "MET07", "from_date": "2026-01-01"}
        ).status_code
        == 422
    )

    ids = {
        key: UUID(create_ticket(owner, oh, category, f"Report {key}")["id"])
        for key in ("old", "risk", "both", "reopened", "historical")
    }
    local_start = datetime(2026, 12, 3, 17, tzinfo=UTC)
    with database.transaction() as db:
        for key, identifier in ids.items():
            row = db.get_one(Ticket, identifier)
            row.created_at = local_start + timedelta(minutes=10)
            row.resolution_started_at = NOW
            row.first_response_at = NOW
            response = row.sla_snapshot[row.priority]["response_seconds"]
            resolution = row.sla_snapshot[row.priority]["resolution_seconds"]
            if key == "old":
                row.created_at = local_start - timedelta(days=60)
            elif key == "risk":
                row.resolution_used_seconds = resolution * 9 // 10
            elif key == "both":
                row.first_response_at = None
                row.created_at = NOW - timedelta(seconds=response * 9 // 10)
                row.resolution_used_seconds = resolution + 1
                row.status = "Pending"
                row.resolution_paused = True
                row.assignee_id = tech_id
            elif key == "reopened":
                row.created_at = local_start - timedelta(hours=2)
                row.status = "In Progress"
                row.assignee_id = tech_id
                row.version = 5
                event(
                    db,
                    admin_id,
                    identifier,
                    2,
                    "ticket.resolved",
                    local_start - timedelta(seconds=1),
                )
                event(db, admin_id, identifier, 3, "ticket.reopened", local_start)
                event(
                    db,
                    admin_id,
                    identifier,
                    4,
                    "ticket.resolved",
                    local_start + timedelta(hours=2),
                )
                event(
                    db,
                    admin_id,
                    identifier,
                    5,
                    "ticket.reopened",
                    local_start + timedelta(hours=3),
                )
            elif key == "historical":
                row.status = "Resolved"
                db.add(
                    TicketSLABreach(
                        ticket_id=identifier,
                        adjustment_revision=0,
                        clock_type="resolution",
                        priority=row.priority,
                        elapsed_seconds=resolution,
                        budget_seconds=resolution,
                        detected_at=NOW,
                        crossed_at=NOW,
                    )
                )

    def read(metric, **params):
        response = manager.get(
            REPORTS,
            params={
                "metric_id": metric,
                "from_date": "2026-12-04",
                "to_date": "2026-12-04",
                "team_id": team,
                **params,
            },
        )
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        return response.json()

    def population(report):
        return {UUID(item["id"]) for item in report["items"]}

    queue = read("MET01", page_size=1)
    pages = [read("MET01", page_size=1, page=page) for page in range(1, 6)]
    assert queue["window"] is None
    assert all(item["total"] == 4 for item in pages)
    assert set.union(*(population(item) for item in pages)) == {
        ids["old"],
        ids["risk"],
        ids["both"],
        ids["reopened"],
    }
    assert not pages[-1]["items"]
    assert population(read("MET02")) == {ids["old"], ids["risk"]}
    assert population(read("MET03")) == {ids["risk"]}
    assert population(read("MET04")) == {ids["both"]}
    cohort = read("MET05")
    assert cohort["total"] == 3
    assert sum(item["total"] for item in cohort["groups"]["state"]) == 3
    assert read("MET06", from_date="2026-12-03")["days"] == [
        {"key": "2026-12-03", "total": 1},
        {"key": "2026-12-04", "total": 3},
    ]
    assert population(read("MET07", day="2026-12-04")) == {ids["reopened"]}
    assert population(read("MET15")) == {ids["historical"]}
