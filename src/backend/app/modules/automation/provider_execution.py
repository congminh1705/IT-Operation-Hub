"""Coordinate a provider wait with separate reserve and settlement transactions."""

import asyncio
import json
from dataclasses import asdict, replace
from hashlib import sha256
from time import monotonic
from uuid import UUID

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.database import Database
from app.modules.automation.budget import (
    ProviderReservation,
    QuotaWindow,
    ReservationRequest,
    reserve,
)
from app.modules.automation.provider import (
    ProviderInput,
    ProviderLimits,
    ProviderResult,
    ProviderTransport,
    call_provider,
    input_size,
)


def settle(
    database: Database,
    window_id: UUID,
    reservation_id: UUID,
    result: ProviderResult,
    output_limit: int,
    clock: Clock,
) -> ProviderResult:
    with database.transaction() as db:
        window = db.get_one(QuotaWindow, window_id, with_for_update=True)
        row = db.get_one(ProviderReservation, reservation_id, with_for_update=True)
        if row.window_id != window.id or row.state != "in_flight":
            raise ValueError("Reservation is not in flight for this window.")
        known = result.usage if result.model_id == row.model_id else None
        if known is not None and (
            known.input_tokens + known.output_tokens > row.reserved_tokens
            or known.output_tokens > output_limit
        ):
            # Preserve measured usage and block any further dispatch on a misbehaving profile.
            window.enabled = False
            result = replace(result, status="invalid", output=None)
        row.state = "settled" if known is not None else "unknown"
        row.outcome = result.status
        row.observed_model = result.model_id
        row.latency_ms = result.latency_ms
        row.settled_at = read_utc(clock)
        if known is not None:
            row.measured_input = known.input_tokens
            row.measured_output = known.output_tokens
            row.cost_microusd = 0
        return result


async def execute_provider_call(
    database: Database,
    window_id: UUID,
    intent_id: UUID,
    attempt: int,
    transport: ProviderTransport,
    request: ProviderInput,
    limits: ProviderLimits,
    clock: Clock,
) -> ProviderResult:
    input_size(request, limits)
    digest = sha256(
        json.dumps(
            [request.model_dump(mode="json"), asdict(limits)], sort_keys=True
        ).encode()
    ).hexdigest()
    receipt = reserve(
        database,
        ReservationRequest(
            window_id,
            intent_id,
            attempt,
            request.mode,
            request.operation,
            limits.model_id,
            digest,
            limits.max_input_bytes + limits.max_output_tokens,
        ),
        clock,
    )
    started = monotonic()
    try:
        result = await call_provider(transport, request, limits)
    except asyncio.CancelledError:
        settle(
            database,
            window_id,
            receipt,
            ProviderResult("cancelled", None, int((monotonic() - started) * 1000)),
            limits.max_output_tokens,
            clock,
        )
        raise
    except Exception:  # noqa: BLE001
        # An unexpected transport failure cannot prove that quota was unused.
        result = ProviderResult("invalid", None, int((monotonic() - started) * 1000))
    return settle(database, window_id, receipt, result, limits.max_output_tokens, clock)
