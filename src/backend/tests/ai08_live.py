"""Opt-in live Flash-Lite calls restricted to synthetic test fixtures."""

import os
from collections.abc import Awaitable, Callable
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.infrastructure.clock import Clock
from app.infrastructure.database import Database
from app.modules.automation.budget import ProviderReservation, QuotaWindow
from app.modules.automation.gemini_demo import MODEL_ID, generate_demo_proposal
from app.modules.automation.provider import ProviderInput, ProviderResult


def live_generator(
    database: Database, clock: Clock
) -> Callable[[ProviderInput], Awaitable[ProviderResult]] | None:
    if os.getenv("ITOH_AI08_LIVE_SMOKE") != "1":
        return None
    instant = clock()
    window_id, intent_id = uuid4(), uuid4()
    with database.transaction() as db:
        db.add(
            QuotaWindow(
                id=window_id,
                account_scope=uuid4(),
                starts_at=instant - timedelta(minutes=1),
                expires_at=instant + timedelta(minutes=1),
                verified_until=instant + timedelta(minutes=1),
                enabled=True,
                verified_free=True,
                model_ids={"generation": [MODEL_ID]},
                request_limit=3,
                token_limit=51200,
            )
        )

    async def generate_effective(request: ProviderInput) -> ProviderResult:
        result = await generate_demo_proposal(
            database,
            window_id,
            intent_id,
            request,
            api_key=os.environ["GEMINI_API_KEY"],
            clock=clock,
        )
        with database.session() as db:
            receipt = db.scalars(
                select(ProviderReservation).where(
                    ProviderReservation.intent_id == intent_id,
                )
            ).one()
            print(
                f"AI08 model={receipt.observed_model} outcome={receipt.outcome} "
                f"elapsed_ms={receipt.latency_ms} reserved={receipt.reserved_tokens} "
                f"input={receipt.measured_input} output={receipt.measured_output} "
                f"cost_microusd={receipt.cost_microusd}"
            )
        return result

    return generate_effective
