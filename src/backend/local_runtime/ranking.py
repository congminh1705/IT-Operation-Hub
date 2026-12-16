"""Opt-in Gemini ranking for the isolated synthetic Wi-Fi exercise only."""

import os
import re
from collections.abc import Callable
from dataclasses import replace
from uuid import UUID

from sqlalchemy import select

from app.infrastructure.clock import Clock
from app.infrastructure.database import Database
from app.modules.automation.budget import BudgetRejected
from app.modules.automation.gemini_demo import MODEL_ID, GeminiDemoTransport
from app.modules.automation.provider import (
    ProviderInput,
    ProviderLimits,
    ProviderResult,
    TransportReply,
)
from app.modules.automation.provider_execution import execute_provider_call
from app.modules.automation.re_evaluation import ReplanGenerator
from app.modules.work_management.models import WorkTask
from app.modules.workforce.models import TaskSkillRequirement
from local_runtime.pilot import WINDOW, local_id


def local_ranker(
    database: Database, clock: Clock
) -> Callable[[UUID, tuple[UUID, ...]], ReplanGenerator | None] | None:
    api_key = os.getenv("GEMINI_API_KEY", "")
    if (
        not api_key
        or os.getenv("ITOH_LOCAL_AI") != "gemini"
        or os.getenv("GEMINI_MODEL") != MODEL_ID
        or database.engine.url.database != "itoh_local"
        or database.engine.url.host != "db"
    ):
        return None
    transport = GeminiDemoTransport(api_key, 15)

    async def send(model: str, request: ProviderInput, cap: int) -> TransportReply:
        reply = await transport(model, request, cap)
        if reply.model_id == "3.5-flash-lite-07-2026":
            return replace(reply, model_id=MODEL_ID)
        return reply

    async def generate(intent: UUID, request: ProviderInput) -> ProviderResult:
        if (
            request.mode != "background"
            or request.operation != "generation"
            or request.response_profile != "candidate_ranking"
            or len(request.sources) != 2
            or any(
                not re.fullmatch(r"Completion in minutes: [0-9]{1,5}", s.excerpt)
                for s in request.sources
            )
        ):
            return ProviderResult("refused", None, 0)
        try:
            return await execute_provider_call(
                database,
                WINDOW,
                intent,
                1,
                send,
                request,
                ProviderLimits(MODEL_ID, 4096, 1024, 18),
                clock,
            )
        except BudgetRejected:
            return ProviderResult("unavailable", None, 0)

    def choose(task_id: UUID, candidates: tuple[UUID, ...]) -> ReplanGenerator | None:
        if set(candidates) != {local_id("TECHNICIAN"), local_id("dispatch-backup")}:
            return None
        with database.session() as db:
            allowed = db.scalar(
                select(WorkTask.id)
                .join(TaskSkillRequirement, TaskSkillRequirement.task_id == WorkTask.id)
                .where(
                    WorkTask.id == task_id,
                    WorkTask.team_id == local_id("team"),
                    TaskSkillRequirement.skill_id == local_id("dispatch-ranking-skill"),
                )
            )
        return generate if allowed else None

    return choose
