"""Guarded synthetic quota ledger for native reporting UI; no provider network."""

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.infrastructure.database import Database
from app.modules.automation.budget import QuotaWindow, ReservationRequest, reserve
from app.modules.automation.provider import ProviderResult, Usage
from app.modules.automation.provider_execution import settle


def seed_ledger(database: Database) -> None:
    assert os.environ["ITOH_REAL_E2E_SCHEMA"].startswith("int01_")
    now = datetime.now(UTC)
    window = uuid4()
    with database.transaction() as db:
        db.add(
            QuotaWindow(
                id=window,
                account_scope=uuid4(),
                starts_at=now - timedelta(minutes=1),
                expires_at=now + timedelta(hours=8),
                verified_until=now + timedelta(hours=8),
                verified_free=True,
                enabled=True,
                request_limit=100,
                token_limit=10000,
                model_ids={"generation": ["int06-synthetic-model"]},
            )
        )
    clock = lambda: now
    for status in ("timeout", "ok"):
        receipt = reserve(
            database,
            ReservationRequest(
                window,
                uuid4(),
                1,
                "assistant",
                "generation",
                "int06-synthetic-model",
                "a" * 64,
                100,
            ),
            clock,
        )
        result = (
            ProviderResult("timeout", None, 40)
            if status == "timeout"
            else ProviderResult("succeeded", "int06-synthetic-model", 20, Usage(20, 10))
        )
        settle(database, window, receipt, result, 80, clock)
