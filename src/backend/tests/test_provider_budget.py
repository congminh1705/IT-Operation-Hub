import asyncio
from uuid import UUID

import pytest

from app.infrastructure.database import Database
from app.modules.automation.provider import (
    ProviderInput,
    ProviderLimits,
    TransportReply,
    call_provider,
)


def test_provider_rejects_invalid_refusal_and_timeout() -> None:
    request = ProviderInput(
        mode="assistant",
        operation="generation",
        instruction="Synthetic case",
        sources=(),
    )
    limits = ProviderLimits("fixture-gemini", 1000, 100, 0.01)

    async def invalid(*args: object) -> TransportReply:
        return TransportReply(
            "fixture-gemini", '{"kind":"proposal","summary":"x","source_ids":["123"]}'
        )

    async def refused(*args: object) -> TransportReply:
        return TransportReply("fixture-gemini", None, refused=True)

    async def timeout(*args: object) -> TransportReply:
        await asyncio.sleep(1)
        return TransportReply("fixture-gemini", None)

    assert asyncio.run(call_provider(invalid, request, limits)).status == "invalid"
    assert asyncio.run(call_provider(refused, request, limits)).status == "refused"
    assert asyncio.run(call_provider(timeout, request, limits)).status == "timeout"


def test_atomic_shared_budget_keeps_unknown_charge(database: Database) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from app.modules.automation.budget import (
        BudgetRejected,
        ProviderReservation,
        QuotaWindow,
        ReservationRequest,
        reserve,
    )

    now = datetime.now(UTC)
    window_id = uuid4()
    with database.transaction() as db:
        db.add(
            QuotaWindow(
                id=window_id,
                account_scope=uuid4(),
                starts_at=now - timedelta(minutes=1),
                expires_at=now + timedelta(hours=1),
                verified_until=now + timedelta(hours=1),
                enabled=True,
                verified_free=True,
                model_ids={
                    "generation": ["fixture-gemini"],
                    "embedding": ["fixture-embed"],
                },
                request_limit=10,
                token_limit=1000,
            )
        )

    def attempt(_: int) -> UUID | None:
        try:
            return reserve(
                database,
                ReservationRequest(
                    window_id,
                    uuid4(),
                    1,
                    "assistant",
                    "generation",
                    "fixture-gemini",
                    "a" * 64,
                    400,
                ),
                lambda: now,
            )
        except BudgetRejected as exc:
            assert str(exc) == "QUOTA_EXHAUSTED"
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        reserved = [value for value in pool.map(attempt, range(2)) if value is not None]
    assert len(reserved) == 1
    with database.transaction() as db:
        row = db.get_one(ProviderReservation, reserved[0])
        row.state = "unknown"
        row.outcome = "timeout"
    reserve(
        database,
        ReservationRequest(
            window_id,
            uuid4(),
            1,
            "background",
            "embedding",
            "fixture-embed",
            "b" * 64,
            390,
        ),
        lambda: now,
    )
    with pytest.raises(BudgetRejected, match="QUOTA_EXHAUSTED"):
        reserve(
            database,
            ReservationRequest(
                window_id,
                uuid4(),
                1,
                "assistant",
                "generation",
                "fixture-gemini",
                "c" * 64,
                201,
            ),
            lambda: now,
        )
    with pytest.raises(BudgetRejected, match="PROVIDER_UNVERIFIED"):
        reserve(
            database,
            ReservationRequest(
                window_id,
                uuid4(),
                1,
                "assistant",
                "generation",
                "paid-fallback",
                "d" * 64,
                1,
            ),
            lambda: now,
        )


def test_provider_execution_settles_usage_and_preserves_timeout_and_cancel(
    database: Database,
) -> None:
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from sqlalchemy import select
    from sqlalchemy.pool import QueuePool

    from app.modules.automation.budget import (
        BudgetRejected,
        ProviderReservation,
        QuotaWindow,
    )
    from app.modules.automation.provider import Usage
    from app.modules.automation.provider_execution import execute_provider_call

    now = datetime.now(UTC)
    window_id = uuid4()
    with database.transaction() as db:
        db.add(
            QuotaWindow(
                id=window_id,
                account_scope=uuid4(),
                starts_at=now - timedelta(minutes=1),
                expires_at=now + timedelta(hours=1),
                verified_until=now + timedelta(hours=1),
                enabled=True,
                verified_free=True,
                model_ids={"generation": ["fixture-gemini"]},
                request_limit=20,
                token_limit=12000,
            )
        )

    request = ProviderInput(
        mode="assistant",
        operation="generation",
        instruction="Synthetic case",
        sources=(),
    )
    limits = ProviderLimits("fixture-gemini", 800, 100, 0.3)
    intent = uuid4()

    async def slow(*args: object) -> TransportReply:
        assert isinstance(database.engine.pool, QueuePool)
        assert database.engine.pool.checkedout() == 0
        await asyncio.sleep(60)
        raise AssertionError("Synthetic blocked provider unexpectedly completed")

    async def succeeds(*args: object) -> TransportReply:
        assert isinstance(database.engine.pool, QueuePool)
        assert database.engine.pool.checkedout() == 0
        return TransportReply(
            "fixture-gemini",
            '{"kind":"clarification","summary":"Need synthetic evidence","source_ids":[]}',
            Usage(70, 18),
        )

    async def missing(*args: object) -> TransportReply:
        return TransportReply(
            "fixture-gemini",
            '{"kind":"clarification","summary":"Need synthetic evidence","source_ids":[]}',
        )

    async def scenario() -> None:
        result = await execute_provider_call(
            database, window_id, intent, 1, slow, request, limits, lambda: now
        )
        assert result.status == "timeout"
        retry = await execute_provider_call(
            database, window_id, intent, 2, succeeds, request, limits, lambda: now
        )
        assert retry.status == "succeeded"
        with pytest.raises(BudgetRejected, match="INVALID_RESERVATION"):
            await execute_provider_call(
                database, window_id, intent, 3, succeeds, request, limits, lambda: now
            )
        unknown = await execute_provider_call(
            database, window_id, missing_id, 1, missing, request, limits, lambda: now
        )
        assert unknown.status == "succeeded" and unknown.usage is None
        started = asyncio.Event()

        async def cancelled(*args: object) -> TransportReply:
            started.set()
            await asyncio.sleep(60)
            raise AssertionError("Synthetic cancelled provider unexpectedly completed")

        running = asyncio.create_task(
            execute_provider_call(
                database,
                window_id,
                cancelled_id,
                1,
                cancelled,
                request,
                limits,
                lambda: now,
            )
        )
        await started.wait()
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running

    missing_id, cancelled_id = uuid4(), uuid4()
    asyncio.run(scenario())
    with database.session() as db:
        rows = {
            (row.intent_id, row.attempt): row
            for row in db.scalars(select(ProviderReservation))
        }
        assert (
            rows[(intent, 1)].state == "unknown"
            and rows[(intent, 1)].cost_microusd is None
        )
        known = rows[(intent, 2)]
        assert (
            known.state,
            known.observed_model,
            known.measured_input,
            known.measured_output,
        ) == (
            "settled",
            "fixture-gemini",
            70,
            18,
        )
        assert known.latency_ms is not None and known.cost_microusd == 0
        assert rows[(missing_id, 1)].state == "unknown"
        assert rows[(cancelled_id, 1)].outcome == "cancelled"
        assert rows[(cancelled_id, 1)].state == "unknown"
