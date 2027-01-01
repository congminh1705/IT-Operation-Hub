from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.infrastructure.events import Actor, Target, enqueue_event
from app.main import create_app
from app.modules.assets.inventory import InventoryAsset
from app.modules.auth.service import AuthService
from app.modules.tickets.models import Ticket, TicketSLABreach

REPORTS = "/api/v1/reports"
NOW = datetime(2026, 12, 4, 5, tzinfo=UTC)


def event(
    db: Session, actor_id: UUID, ticket_id: UUID, version: int, name: str, at: datetime
) -> UUID:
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

    def read(metric: str, **params: str | int) -> dict[str, Any]:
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
        payload = response.json()
        assert isinstance(payload, dict)
        return payload

    def population(report: dict[str, Any]) -> set[UUID]:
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


def test_report_duration_and_workload_use_native_histories(database: Database) -> None:
    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    admin, owner = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    admin_id, _ = actor(database, admin, "ADMIN")
    _, oh = actor(database, owner, "REQUESTER")
    identifiers = {
        key: UUID(create_ticket(owner, oh, category, f"Duration {key}")["id"])
        for key in ("reopened", "early", "same_day", "unassigned")
    }
    local_start = datetime(2026, 12, 3, 17, tzinfo=UTC)
    with database.transaction() as db:
        reopened = db.get_one(Ticket, identifiers["reopened"])
        reopened.created_at = local_start - timedelta(hours=5)
        reopened.status = "In Progress"
        reopened.assignee_id = admin_id
        reopened.version = 8
        reopened.resolution_started_at = local_start + timedelta(hours=4)
        for version, hours, kind in [
            (2, -3, "ticket.pending"),
            (3, 0, "ticket.resumed"),
            (4, 1, "ticket.resolved"),
            (5, 2, "ticket.reopened"),
            (6, 2.5, "ticket.resolved"),
            (7, 4, "ticket.reopened"),
        ]:
            event(
                db,
                admin_id,
                reopened.id,
                version,
                kind,
                local_start + timedelta(hours=hours),
            )

        for key, started, duration in (
            ("early", local_start - timedelta(hours=3), 3600),
            ("same_day", local_start, 7200),
        ):
            row = db.get_one(Ticket, identifiers[key])
            row.created_at = started
            row.status = "Resolved"
            row.version = 2
            event(
                db,
                admin_id,
                row.id,
                2,
                "ticket.resolved",
                started + timedelta(seconds=duration),
            )

    def read(metric: str, **params: str | int) -> dict[str, Any]:
        response = admin.get(
            REPORTS,
            params={
                "metric_id": metric,
                "from_date": "2026-12-03",
                "to_date": "2026-12-04",
                **params,
            },
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert isinstance(payload, dict)
        return payload

    actual = read("MET08")
    assert actual["sample_count"] == actual["total"] == 3
    assert actual["mean_active_seconds"] == 7800
    assert {
        UUID(item["id"]): item["active_resolution_seconds"] for item in actual["items"]
    } == {
        identifiers["reopened"]: 12600,
        identifiers["early"]: 3600,
        identifiers["same_day"]: 7200,
    }
    empty = read("MET08", from_date="2026-12-01", to_date="2026-12-01")
    assert empty["total"] == empty["sample_count"] == 0
    assert empty["mean_active_seconds"] is None

    workload = read("MET09")
    assert workload["total"] == 2 and workload["window"] is None
    assert [
        (row["assignee_id"], row["total"], row["in_progress"])
        for row in workload["workload"]
    ] == [(None, 1, 0), (str(admin_id), 1, 1)]
    assert (
        UUID(read("MET09", assignee="unassigned")["items"][0]["id"])
        == identifiers["unassigned"]
    )
    assert (
        UUID(read("MET09", assignee=str(admin_id))["items"][0]["id"])
        == identifiers["reopened"]
    )


def test_warranty_local_bounds_scope_and_paging(database: Database) -> None:
    _, team = prepare_catalog(database)
    instant = datetime(2026, 12, 3, 17, 15, tzinfo=UTC)
    app = create_app(AuthService(database, clock=lambda: instant), SETTINGS)
    admin, manager, owner, tech = [TestClient(app, base_url=ORIGIN) for _ in range(4)]
    admin_id, _ = actor(database, admin, "ADMIN")
    actor(database, manager, "IT_MANAGER")
    actor(database, owner, "REQUESTER")
    actor(database, tech, "TECHNICIAN")
    filters = {"metric_id": "MET10"}
    assert owner.get(REPORTS, params=filters).status_code == 403
    assert tech.get(REPORTS, params=filters).status_code == 403
    assert (
        admin.get(REPORTS, params={**filters, "warranty_bucket": "outside"}).status_code
        == 422
    )
    assert admin.get(REPORTS, params={**filters, "priority": "P2"}).status_code == 422
    today = date(2026, 12, 4)
    end = today + timedelta(days=30)
    with database.transaction() as db:
        for code, expiry, state in (
            ("TODAY", today, "In Use"),
            ("LAST", end, "Under Repair"),
            ("OUTSIDE", end + timedelta(days=1), "In Stock"),
            ("EXPIRED", today - timedelta(days=1), "In Stock"),
            ("UNKNOWN", None, "In Stock"),
            ("RETIRED", today, "Retired"),
        ):
            db.add(
                InventoryAsset(
                    id=uuid4(),
                    team_id=UUID(team),
                    code=code,
                    asset_type="LAPTOP",
                    state=state,
                    serial="INTERNAL-" + code,
                    source_ref="fixture",
                    source_version=1,
                    version=1,
                    recorded_at=instant,
                    recorded_by=admin_id,
                    warranty_expiry=expiry,
                )
            )

    def read(client: TestClient = manager, **params: str | int) -> dict[str, Any]:
        response = client.get(REPORTS, params={**filters, **params})
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        payload = response.json()
        assert isinstance(payload, dict)
        return payload

    first = read(page_size=1, team_id=team)
    next_page = read(client=admin, page_size=1, page=2, team_id=team)
    assert datetime.fromisoformat(first["as_of"]) == instant
    assert first["today"] == today.isoformat() and first["through"] == end.isoformat()
    assert first["expiring_total"] == first["total"] == next_page["total"] == 2
    assert first["expired_total"] == first["unknown_total"] == 1
    assert {first["items"][0]["code"], next_page["items"][0]["code"]} == {
        "TODAY",
        "LAST",
    }
    assert "serial" not in first["items"][0]
    assert read(warranty_bucket="EXPIRED")["items"][0]["code"] == "EXPIRED"
    assert read(warranty_bucket="UNKNOWN")["items"][0]["code"] == "UNKNOWN"
    assert read(team_id=str(uuid4()))["total"] == 0


def test_large_queue_page(database: Database) -> None:
    from time import perf_counter

    from sqlalchemy import insert

    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    admin, owner = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    actor(database, admin, "ADMIN")
    _, headers = actor(database, owner, "REQUESTER")
    identifier = UUID(create_ticket(owner, headers, category, "Queue benchmark")["id"])
    with database.transaction() as db:
        seed = db.get_one(Ticket, identifier)
        values = {c.name: getattr(seed, c.name) for c in Ticket.__table__.columns}
        db.execute(
            insert(Ticket),
            [dict(values, id=uuid4(), code=f"BENCH-{i:06d}") for i in range(999)],
        )
    started = perf_counter()
    for page, expected in [(1, 20), (50, 20), (51, 0)]:
        response = admin.get(
            REPORTS, params={"metric_id": "MET01", "page": page, "page_size": 20}
        )
        assert response.status_code == 200
        assert response.json()["total"] == 1000
        assert len(response.json()["items"]) == expected
    print(f"MET01 1000 tickets, three reads: {perf_counter() - started:.3f}s")
