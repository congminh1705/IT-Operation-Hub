from datetime import UTC, datetime

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService


def test_report_fact_projection_uses_same_scoped_snapshot(database: Database) -> None:
    now = datetime.now(UTC)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    admin, manager, owner, tech = [TestClient(app, base_url=ORIGIN) for _ in range(4)]
    _, ah = actor(database, admin, "ADMIN")
    actor(database, manager, "IT_MANAGER")
    actor(database, owner, "REQUESTER")
    actor(database, tech, "TECHNICIAN")
    category, _ = prepare_catalog(database)
    create_ticket(admin, ah, category, "INT06 native fact provenance")
    endpoint = "/api/v1/assistant/report-facts"
    assert (
        TestClient(app, base_url=ORIGIN).get(endpoint + "?metric_id=MET01").status_code
        == 401
    )
    for denied in (owner, tech):
        assert denied.get(endpoint + "?metric_id=MET01").status_code == 403
    for viewer in (admin, manager):
        for metric, path in (
            ("MET01", "/reports"),
            ("MET08", "/reports"),
            ("MET19", "/reports/coordination"),
        ):
            native = viewer.get(f"/api/v1{path}?metric_id={metric}")
            projected = viewer.get(endpoint + f"?metric_id={metric}")
            assert native.status_code == projected.status_code == 200
            expected = native.json()
            expected.pop("items")
            assert projected.json()["facts"] == expected
            assert projected.headers["cache-control"] == "no-store"
    assert manager.get(endpoint + "?metric_id=MET22").status_code == 403
    usage = admin.get(endpoint + "?metric_id=MET22")
    assert usage.status_code == 200
    assert usage.json()["facts"]["totals"]["estimated_cost_microusd"] is None
    empty = admin.get(endpoint + "?metric_id=MET08").json()["facts"]
    assert empty["mean_active_seconds"] is None and empty["sample_count"] == 0
    for suffix in (
        "metric_id=MET01&state=New&priority=P3",
        "metric_id=MET10&warranty_bucket=UNKNOWN",
    ):
        native = admin.get("/api/v1/reports?" + suffix)
        projected = admin.get(endpoint + "?" + suffix)
        assert native.status_code == projected.status_code == 200
        expected = native.json()
        expected.pop("items")
        assert projected.json()["facts"] == expected
    assert admin.get(endpoint + "?metric_id=MET99").status_code == 422
    assert (
        admin.get(
            endpoint + "?metric_id=MET06&from_date=2026-12-20&to_date=2026-12-01"
        ).status_code
        == 422
    )
