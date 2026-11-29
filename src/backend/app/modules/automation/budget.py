"""Atomic provider quota reservations for the zero-paid-spend DEMO tier."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    case,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.database import Database
from app.infrastructure.models import Base
from app.modules.automation.provider import Mode, Operation

MAX_ATTEMPTS = 2


class QuotaWindow(Base):
    __tablename__ = "provider_quota_window"
    __table_args__ = (
        UniqueConstraint("account_scope", "starts_at", name="uq_provider_window_start"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_scope: Mapped[UUID] = mapped_column(index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verified_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verified_free: Mapped[bool]
    enabled: Mapped[bool]
    model_ids: Mapped[dict[str, list[str]]] = mapped_column(JSONB)
    request_limit: Mapped[int]
    token_limit: Mapped[int] = mapped_column(BigInteger)


class ProviderReservation(Base):
    __tablename__ = "provider_reservation"
    __table_args__ = (
        UniqueConstraint("intent_id", "attempt", name="uq_provider_intent_attempt"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    window_id: Mapped[UUID] = mapped_column(
        ForeignKey("provider_quota_window.id"), index=True
    )
    intent_id: Mapped[UUID]
    attempt: Mapped[int]
    mode: Mapped[str] = mapped_column(String(12))
    operation: Mapped[str] = mapped_column(String(12))
    model_id: Mapped[str] = mapped_column(String(100))
    request_digest: Mapped[str] = mapped_column(String(64))
    reserved_tokens: Mapped[int]
    state: Mapped[str] = mapped_column(String(12))
    outcome: Mapped[str | None] = mapped_column(String(16))
    measured_input: Mapped[int | None]
    measured_output: Mapped[int | None]
    observed_model: Mapped[str | None] = mapped_column(String(100))
    latency_ms: Mapped[int | None]
    cost_microusd: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BudgetRejected(Exception):
    pass


@dataclass(frozen=True)
class ReservationRequest:
    window_id: UUID
    intent_id: UUID
    attempt: int
    mode: Mode
    operation: Operation
    model_id: str
    request_digest: str
    token_units: int


def reserve(
    database: Database,
    request: ReservationRequest,
    clock: Clock,
) -> UUID:
    if (
        not 1 <= request.attempt <= MAX_ATTEMPTS
        or not 1 <= request.token_units <= 100_000
    ):
        raise BudgetRejected("INVALID_RESERVATION")
    with database.transaction() as db:
        window = db.get(QuotaWindow, request.window_id, with_for_update=True)
        now = read_utc(clock)
        if (
            window is None
            or not window.enabled
            or not window.verified_free
            or not window.starts_at
            <= now
            < min(window.expires_at, window.verified_until)
            or request.model_id not in window.model_ids.get(request.operation, [])
        ):
            raise BudgetRejected("PROVIDER_UNVERIFIED")
        active_windows = db.scalar(
            select(func.count())
            .select_from(QuotaWindow)
            .where(
                QuotaWindow.account_scope == window.account_scope,
                QuotaWindow.enabled.is_(True),
                QuotaWindow.starts_at <= now,
                QuotaWindow.expires_at > now,
            )
        )
        if active_windows != 1:
            raise BudgetRejected("AMBIGUOUS_QUOTA_WINDOW")
        if request.attempt > 1:
            previous = db.scalar(
                select(ProviderReservation).where(
                    ProviderReservation.intent_id == request.intent_id,
                    ProviderReservation.attempt == request.attempt - 1,
                )
            )
            if (
                previous is None
                or previous.outcome not in {"timeout", "unavailable"}
                or previous.window_id != request.window_id
                or previous.model_id != request.model_id
                or previous.operation != request.operation
                or previous.mode != request.mode
                or previous.request_digest != request.request_digest
            ):
                raise BudgetRejected("RETRY_NOT_ALLOWED")
        charge = case(
            (
                ProviderReservation.state == "settled",
                ProviderReservation.measured_input.cast(BigInteger)
                + ProviderReservation.measured_output,
            ),
            else_=ProviderReservation.reserved_tokens,
        )
        grouped = db.execute(
            select(ProviderReservation.mode, func.count(), func.sum(charge))
            .where(
                ProviderReservation.window_id == window.id,
                ProviderReservation.state != "released",
            )
            .group_by(ProviderReservation.mode)
        ).all()
        total_requests = sum(count for _, count, _ in grouped)
        total_tokens = sum(tokens for _, _, tokens in grouped)
        own_requests, own_tokens = next(
            (
                (count, tokens)
                for mode, count, tokens in grouped
                if mode == request.mode
            ),
            (0, 0),
        )
        share = 60 if request.mode == "assistant" else 40
        if (
            total_requests + 1 > window.request_limit
            or total_tokens + request.token_units > window.token_limit
            or own_requests + 1 > window.request_limit * share // 100
            or own_tokens + request.token_units > window.token_limit * share // 100
        ):
            raise BudgetRejected("QUOTA_EXHAUSTED")
        identifier = db.scalar(
            insert(ProviderReservation)
            .values(
                id=uuid4(),
                window_id=window.id,
                intent_id=request.intent_id,
                attempt=request.attempt,
                mode=request.mode,
                operation=request.operation,
                model_id=request.model_id,
                request_digest=request.request_digest,
                reserved_tokens=request.token_units,
                state="in_flight",
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=["intent_id", "attempt"])
            .returning(ProviderReservation.id)
        )
        if not isinstance(identifier, UUID):
            raise BudgetRejected("DUPLICATE_PROVIDER_ATTEMPT")
        return identifier
