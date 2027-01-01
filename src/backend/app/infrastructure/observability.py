"""Request telemetry with bounded dimensions and no raw URLs or user input."""

import json
import logging
from contextvars import ContextVar
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from uuid import uuid4

from sqlalchemy import event
from sqlalchemy.engine import Engine
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("uvicorn.error.itoh")


@dataclass
class RequestStats:
    identifier: str
    queries: int = 0
    database_ms: float = 0


_current: ContextVar[RequestStats | None] = ContextVar("request_stats", default=None)


def request_identifier() -> str:
    stats = _current.get()
    return stats.identifier if stats else str(uuid4())


def emit(name: str, **fields: str | float | bool | None) -> None:
    stats = _current.get()
    if stats:
        fields["request_id"] = stats.identifier
    logger.info(json.dumps({"event": name, **fields}))


def observe_database(engine: Engine) -> None:
    """Time successful cursor executions without collecting statement text or parameters."""

    @event.listens_for(engine, "before_cursor_execute")
    def start(
        connection: Any,
        cursor: Any,
        statement: Any,
        parameters: Any,
        context: Any,
        many: bool,
    ) -> None:
        if _current.get() is not None:
            context.itoh_started = perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def end(
        connection: Any,
        cursor: Any,
        statement: Any,
        parameters: Any,
        context: Any,
        many: bool,
    ) -> None:
        stats = _current.get()
        started = getattr(context, "itoh_started", None)
        if stats and started is not None:
            stats.queries += 1
            stats.database_ms += (perf_counter() - started) * 1000


class RequestTelemetry:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = perf_counter()
        request_id = str(uuid4())
        stats = RequestStats(request_id)
        token = _current.set(stats)
        status = 500
        completed = False

        async def observe(message: Message) -> None:
            nonlocal status, completed
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).append(
                    (b"x-request-id", request_id.encode())
                )
            await send(message)
            if message["type"] == "http.response.body" and not message.get(
                "more_body", False
            ):
                completed = True

        try:
            await self.app(scope, receive, observe)
        finally:
            _current.reset(token)
            emit(
                "http_request",
                request_id=request_id,
                route=getattr(scope.get("route"), "path", "unmatched"),
                status=status,
                completed=completed,
                duration_ms=round((perf_counter() - started) * 1000, 2),
                db_queries=stats.queries,
                db_ms=round(stats.database_ms, 2),
            )
