"""Resolve bounded report intents through the same queries as native reports."""

import re
from datetime import date, datetime
from json import dumps
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy.orm import Session

from app.modules.auth.models import Account
from app.modules.reports.coordination import (
    CoordinationFilters,
    CoordinationMetric,
    coordination_report,
)
from app.modules.reports.tickets import (
    ReportFilters,
    ReportMetric,
    ReportPeriodFilters,
    require_management,
    ticket_report,
)
from app.modules.reports.usage import usage_report
from app.modules.reports.warranty import warranty_report
from app.modules.sla.policy import Priority
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.service import TicketStatus

METRIC_CODE = re.compile(r"\bMET\d+\b", re.IGNORECASE)
ALIASES = {
    "overdue tickets": "MET04",
    "yêu cầu quá hạn": "MET04",
    "mean resolution": "MET08",
    "thời gian xử lý trung bình": "MET08",
    "ai usage": "MET22",
    "mức sử dụng ai": "MET22",
}
ORG_METRICS = (
    {metric.value for metric in ReportMetric}
    | {metric.value for metric in CoordinationMetric}
    | {"MET22"}
)


class ReportFactsQuery(ReportPeriodFilters):
    metric_id: str = Field(min_length=5, max_length=5)
    day: date | None = None
    state: TicketStatus | None = None
    priority: Priority | None = None
    assignee: UUID | Literal["unassigned"] | None = None
    warranty_bucket: Literal["EXPIRING", "EXPIRED", "UNKNOWN"] | None = None


class ReportFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric_id: str
    scope: str
    source: str
    report_path: str
    facts: dict[str, JsonValue]

    def highlights(self) -> tuple[str, ...]:
        total = self.facts["total"]
        if total == 0:
            return ("No data for the selected filters.",)
        count = f"{total} records or groups match the selected report."
        mean = self.facts.get("mean_active_seconds")
        if self.metric_id == "MET08":
            return (
                f"Mean active resolution (seconds): {mean if mean is not None else '—'}.",
                count,
            )
        if self.metric_id == "MET22":
            return ("Unavailable usage and cost fields are unknown.", count)
        return (count,)

    def explanation(self, highlight: str | None) -> str:
        """Render source-owned facts with an explicit empty/unknown distinction."""
        lines = [
            f"{self.metric_id} · {self.scope} · {self.source}",
            f"As of {self.facts['as_of']}",
        ]
        highlights = self.highlights()
        lines.append(highlight if highlight in highlights else highlights[0])
        if self.metric_id == "MET08" and self.facts["mean_active_seconds"] is None:
            lines.append("Mean active resolution (seconds): —")
        if self.metric_id == "MET22":
            lines.append("Unavailable usage and cost fields are unknown.")
        lines.append(dumps(self.facts, ensure_ascii=False, indent=2, allow_nan=False))
        return "\n".join(lines)


def resolve_metric(question: str) -> str:
    normalized = " ".join(question.casefold().split())
    matches = {match.group().upper() for match in METRIC_CODE.finditer(normalized)}
    matches.update(
        metric
        for phrase, metric in ALIASES.items()
        if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", normalized)
    )
    if len(matches) == 1:
        metric = next(iter(matches))
        if metric in ORG_METRICS:
            return metric
    raise TicketCommandRejected(422, "UNSUPPORTED_REPORT_INTENT")


def read_report_facts(
    db: Session,
    actor: Account,
    question: str,
    filters: ReportPeriodFilters,
    now: datetime,
    detailed_filters: ReportFilters | None = None,
) -> ReportFacts:
    require_management(actor)
    metric = resolve_metric(question)
    values = filters.model_dump()
    source = "MANAGEMENT_TICKET_REPORT"
    endpoint = "/api/v1/reports"
    report: BaseModel
    if metric == "MET22":
        report = usage_report(db, actor, filters, now)
        source = "SHARED_PROVIDER_QUOTA_LEDGER"
        endpoint += "/usage"
    elif metric in {value.value for value in CoordinationMetric}:
        report = coordination_report(
            db,
            actor,
            CoordinationFilters(**values, metric_id=CoordinationMetric(metric)),
            now,
        )
        source = "COORDINATION_REPORT"
        endpoint += "/coordination"
    else:
        ticket_filters = detailed_filters or ReportFilters(
            **values, metric_id=ReportMetric(metric)
        )
        if ticket_filters.metric_id == ReportMetric.WARRANTY:
            report = warranty_report(db, actor, ticket_filters, now)
            source = "ASSET_WARRANTY_REPORT"
        else:
            report = ticket_report(db, actor, ticket_filters, now)
    facts = report.model_dump(mode="json", exclude={"items"})
    params = {
        key: value for key, value in facts["filters"].items() if value is not None
    }
    return ReportFacts(
        metric_id=metric,
        scope=(
            "SHARED_PROVIDER_LEDGER"
            if metric == "MET22"
            else "VISIBLE_TEAMS"
            if actor.role == "IT_MANAGER"
            else "ORGANIZATION"
        ),
        source=source,
        report_path=f"{endpoint}?{urlencode(params)}",
        facts=facts,
    )
