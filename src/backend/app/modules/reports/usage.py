"""Project privacy-preserving MET22 totals from the shared quota ledger."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import Account
from app.modules.automation.budget import ProviderReservation, QuotaWindow
from app.modules.reports.tickets import ReportPeriodFilters, ReportWindow, report_window
from app.modules.tickets.assignment import TicketCommandRejected


class UsageWindowFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    window_id: UUID
    window_starts_at: datetime
    window_expires_at: datetime
    request_limit: int
    token_limit: int
    mode: str
    operation: str
    requested_model: str
    observed_model: str | None
    totals: "UsageTotals"


class UsageTotals(BaseModel):
    model_config = ConfigDict(extra="forbid")
    charged_requests: int = 0
    charged_tokens: int = 0
    measured_attempts: int = 0
    measured_input_tokens: int | None = None
    measured_output_tokens: int | None = None
    reserved_attempts: int = 0
    reserved_tokens: int = 0
    unknown_attempts: int = 0
    unknown_held_tokens: int = 0
    released_attempts: int = 0
    provider_wait_samples: int = 0
    provider_wait_total_ms: int | None = None
    verified_free_cost_samples: int = 0
    verified_free_cost_microusd: int | None = None
    estimated_cost_microusd: int | None = None


class UsageReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric_id: Literal["MET22"] = "MET22"
    as_of: datetime
    filters: ReportPeriodFilters
    window: ReportWindow
    source: Literal["SHARED_PROVIDER_QUOTA_LEDGER"] = "SHARED_PROVIDER_QUOTA_LEDGER"
    totals: UsageTotals
    total: int
    items: list[UsageWindowFact]


def record(
    totals: UsageTotals, row: ProviderReservation, *, verified_free: bool
) -> None:
    if row.state == "released":
        totals.released_attempts += 1
        return
    totals.charged_requests += 1
    if row.latency_ms is not None:
        totals.provider_wait_samples += 1
        totals.provider_wait_total_ms = (
            totals.provider_wait_total_ms or 0
        ) + row.latency_ms
    if (
        row.state == "settled"
        and row.measured_input is not None
        and row.measured_output is not None
    ):
        totals.measured_attempts += 1
        totals.measured_input_tokens = (
            totals.measured_input_tokens or 0
        ) + row.measured_input
        totals.measured_output_tokens = (
            totals.measured_output_tokens or 0
        ) + row.measured_output
        totals.charged_tokens += row.measured_input + row.measured_output
        if verified_free and row.cost_microusd == 0:
            totals.verified_free_cost_samples += 1
            totals.verified_free_cost_microusd = 0
        return
    totals.charged_tokens += row.reserved_tokens
    if row.state == "in_flight":
        totals.reserved_attempts += 1
        totals.reserved_tokens += row.reserved_tokens
    else:
        totals.unknown_attempts += 1
        totals.unknown_held_tokens += row.reserved_tokens


def usage_report(
    db: Session,
    actor: Account,
    filters: ReportPeriodFilters,
    now: datetime,
) -> UsageReport:
    # Ledger records lack team authorization provenance and may include private chat.
    if actor.role != "ADMIN":
        raise TicketCommandRejected(403, "FORBIDDEN")
    if filters.team_id is not None:
        raise TicketCommandRejected(422, "INVALID_REPORT_FILTER")
    window = report_window(filters, now)
    groups: dict[tuple[UUID, str, str, str, str | None], UsageWindowFact] = {}
    totals = UsageTotals()
    rows = db.execute(
        select(ProviderReservation, QuotaWindow)
        .join(QuotaWindow, QuotaWindow.id == ProviderReservation.window_id)
        .where(
            ProviderReservation.created_at >= window.start_at,
            ProviderReservation.created_at < window.end_before,
            ProviderReservation.created_at <= now,
        )
        .order_by(
            QuotaWindow.starts_at,
            QuotaWindow.id,
            ProviderReservation.mode,
            ProviderReservation.operation,
            ProviderReservation.model_id,
            ProviderReservation.observed_model,
        )
        .execution_options(yield_per=250)
    )
    for row, quota in rows:
        key = (quota.id, row.mode, row.operation, row.model_id, row.observed_model)
        if key not in groups:
            groups[key] = UsageWindowFact(
                window_id=quota.id,
                window_starts_at=quota.starts_at,
                window_expires_at=quota.expires_at,
                request_limit=quota.request_limit,
                token_limit=quota.token_limit,
                mode=row.mode,
                operation=row.operation,
                requested_model=row.model_id,
                observed_model=row.observed_model,
                totals=UsageTotals(),
            )
        record(groups[key].totals, row, verified_free=quota.verified_free)
        record(totals, row, verified_free=quota.verified_free)
    items = list(groups.values())
    start = (filters.page - 1) * filters.page_size
    return UsageReport(
        as_of=now,
        filters=filters,
        window=window,
        totals=totals,
        total=len(items),
        items=items[start : start + filters.page_size],
    )
