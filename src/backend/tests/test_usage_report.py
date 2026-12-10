from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.automation.budget import (
    ProviderReservation,
    QuotaWindow,
    ReservationRequest,
    reserve,
)
from app.modules.automation.provider import ProviderResult, Usage
from app.modules.automation.provider_execution import settle

URL = "/api/v1/reports/usage"
NOW = datetime(2026, 12, 4, 5, tzinfo=UTC)


def test_usage_report_reconciles_shared_ledger_and_missing_usage(
    database: Database,
) -> None:
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    admin, manager = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    actor(database, admin, "ADMIN")
    actor(database, manager, "IT_MANAGER")
    clock = lambda: NOW
    assert manager.get(URL).status_code == 403
    assert admin.get(URL, params={"team_id": str(uuid4())}).status_code == 422
    empty = admin.get(URL).json()["totals"]
    assert empty["measured_input_tokens"] is None
    assert empty["verified_free_cost_microusd"] is None

    quota_id = uuid4()
    with database.transaction() as db:
        db.add(
            QuotaWindow(
                id=quota_id,
                account_scope=uuid4(),
                starts_at=NOW - timedelta(hours=1),
                expires_at=NOW + timedelta(hours=1),
                verified_until=NOW + timedelta(hours=1),
                verified_free=True,
                enabled=True,
                request_limit=100,
                token_limit=10_000,
                model_ids={"generation": ["model-fixture"]},
            )
        )
    intent = uuid4()
    first = reserve(
        database,
        ReservationRequest(
            quota_id,
            intent,
            1,
            "assistant",
            "generation",
            "model-fixture",
            "a" * 64,
            100,
        ),
        clock,
    )
    settle(database, quota_id, first, ProviderResult("timeout", None, 40), 80, clock)
    retry = reserve(
        database,
        ReservationRequest(
            quota_id,
            intent,
            2,
            "assistant",
            "generation",
            "model-fixture",
            "a" * 64,
            100,
        ),
        clock,
    )
    settle(
        database,
        quota_id,
        retry,
        ProviderResult("succeeded", "model-fixture", 20, Usage(20, 10)),
        80,
        clock,
    )
    reserve(
        database,
        ReservationRequest(
            quota_id,
            uuid4(),
            1,
            "background",
            "generation",
            "model-fixture",
            "b" * 64,
            80,
        ),
        clock,
    )
    missing = reserve(
        database,
        ReservationRequest(
            quota_id,
            uuid4(),
            1,
            "background",
            "generation",
            "model-fixture",
            "c" * 64,
            90,
        ),
        clock,
    )
    settle(
        database,
        quota_id,
        missing,
        ProviderResult("succeeded", "model-fixture", 10),
        80,
        clock,
    )
    released = reserve(
        database,
        ReservationRequest(
            quota_id,
            uuid4(),
            1,
            "background",
            "generation",
            "model-fixture",
            "d" * 64,
            90,
        ),
        clock,
    )
    with database.transaction() as db:
        db.get_one(ProviderReservation, released).state = "released"

    response = admin.get(
        URL, params={"from_date": "2026-12-04", "to_date": "2026-12-04"}
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert str(intent) not in response.text and "request_digest" not in response.text
    body = response.json()
    totals = body["totals"]
    assert totals["charged_requests"] == 4
    assert totals["charged_tokens"] == 300
    assert totals["measured_attempts"] == 1
    assert (
        totals["measured_input_tokens"] == 20 and totals["measured_output_tokens"] == 10
    )
    assert totals["reserved_attempts"] == 1 and totals["reserved_tokens"] == 80
    assert totals["unknown_attempts"] == 2 and totals["unknown_held_tokens"] == 190
    assert totals["released_attempts"] == 1
    assert (
        totals["provider_wait_samples"] == 3 and totals["provider_wait_total_ms"] == 70
    )
    assert (
        totals["verified_free_cost_samples"] == 1
        and totals["verified_free_cost_microusd"] == 0
    )
    assert totals["estimated_cost_microusd"] is None
    assert sum(item["totals"]["charged_tokens"] for item in body["items"]) == 300
    assert (
        admin.get(URL, params={"page": 20, "page_size": 1}).json()["totals"] == totals
    )
