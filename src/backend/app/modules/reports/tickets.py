"""Management report populations sourced from native tickets and events."""

from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Select, func, select, true
from sqlalchemy.orm import Session

from app.infrastructure.models import DomainEvent
from app.modules.auth.models import Account
from app.modules.sla.policy import Priority
from app.modules.sla.queries import UNFINISHED_TICKETS, unfinished_pressure
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.dashboard import DashboardTicket, dashboard_ticket
from app.modules.tickets.models import Ticket, TicketSLABreach
from app.modules.tickets.read import TicketAccess
from app.modules.tickets.service import TicketStatus
from app.modules.workforce.calendar import BUSINESS_ZONE


class ReportMetric(StrEnum):
    UNFINISHED = "MET01"
    UNASSIGNED = "MET02"
    SLA_RISK = "MET03"
    SLA_BREACH = "MET04"
    COHORT = "MET05"
    CREATED = "MET06"
    RESOLVED = "MET07"
    ACTIVE_RESOLUTION = "MET08"
    WORKLOAD = "MET09"
    WARRANTY = "MET10"
    HISTORICAL_BREACH = "MET15"


QUEUE_METRICS = {
    ReportMetric.UNFINISHED,
    ReportMetric.UNASSIGNED,
    ReportMetric.SLA_RISK,
    ReportMetric.SLA_BREACH,
    ReportMetric.WORKLOAD,
}
DAILY_METRICS = {ReportMetric.CREATED, ReportMetric.RESOLVED}
RESOLUTION_METRICS = {ReportMetric.RESOLVED, ReportMetric.ACTIVE_RESOLUTION}
STOP_EVENTS = {"ticket.pending", "ticket.resolved", "ticket.cancelled"}
RESUME_EVENTS = {"ticket.resumed", "ticket.reopened"}


class ReportPeriodFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_date: date | None = None
    to_date: date | None = None
    team_id: UUID | None = None
    page: int = Field(default=1, ge=1, le=1_000_000)
    page_size: int = Field(default=20, ge=1, le=100)


class ReportFilters(ReportPeriodFilters):
    metric_id: ReportMetric
    day: date | None = None
    state: TicketStatus | None = None
    priority: Priority | None = None
    assignee: UUID | Literal["unassigned"] | None = None
    warranty_bucket: Literal["EXPIRING", "EXPIRED", "UNKNOWN"] | None = None


class ReportWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_date: date
    to_date: date
    start_at: datetime
    end_before: datetime
    timezone: str = BUSINESS_ZONE.key


class ReportBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    total: int


class TicketCohortGroups(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: list[ReportBucket]
    priority: list[ReportBucket]
    team: list[ReportBucket]


class ReportTicket(DashboardTicket):
    team_id: UUID
    assignee_id: UUID | None
    created_at: datetime
    latest_resolved_at: datetime | None
    active_resolution_seconds: int | None = None


class WorkloadBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignee_id: UUID | None
    total: int = 0
    in_progress: int = 0
    pending: int = 0
    overdue: int = 0


class TicketMetricReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime
    filters: ReportFilters
    window: ReportWindow | None
    items: list[ReportTicket]
    total: int
    groups: TicketCohortGroups | None = None
    days: list[ReportBucket] = Field(default_factory=list)
    mean_active_seconds: float | None = None
    sample_count: int | None = None
    workload: list[WorkloadBucket] = Field(default_factory=list)


def require_management(actor: Account) -> None:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")


def report_window(filters: ReportPeriodFilters, now: datetime) -> ReportWindow:
    today = now.astimezone(BUSINESS_ZONE).date()
    end = filters.to_date or today
    # Allow the same inclusive 31-day window as the report UI.
    if end < date.min + timedelta(days=7) or end == date.max:
        raise TicketCommandRejected(422, "INVALID_REPORT_WINDOW")
    start = filters.from_date or end - timedelta(days=6)
    if start < date.min + timedelta(days=1) or not 0 <= (end - start).days < 31:
        raise TicketCommandRejected(422, "INVALID_REPORT_WINDOW")
    return ReportWindow(
        from_date=start,
        to_date=end,
        start_at=datetime.combine(start, time.min, BUSINESS_ZONE),
        end_before=datetime.combine(end + timedelta(days=1), time.min, BUSINESS_ZONE),
    )


def buckets(counts: Counter[str]) -> list[ReportBucket]:
    return [ReportBucket(key=key, total=total) for key, total in sorted(counts.items())]


def active_resolution_seconds(
    ticket: Ticket,
    resolved_at: datetime,
    events: list[tuple[str, datetime]],
) -> int | None:
    active_since: datetime | None = ticket.created_at
    seconds = 0
    latest = None
    for event, occurred_at in events:
        if occurred_at > resolved_at:
            break
        if occurred_at < ticket.created_at:
            return None
        if event in STOP_EVENTS:
            if active_since is not None:
                seconds += int((occurred_at - active_since).total_seconds())
                active_since = None
            elif event != "ticket.cancelled":
                return None
            if event == "ticket.resolved" and occurred_at == resolved_at:
                latest = seconds
        elif event in RESUME_EVENTS:
            if active_since is not None:
                return None
            active_since = occurred_at
    return latest


def report_rows(
    db: Session,
    query: Select[Ticket, datetime],
    metric: ReportMetric,
    now: datetime,
) -> Iterator[tuple[Ticket, datetime | None, int | None]]:
    rows = db.execute(query.execution_options(yield_per=250))
    if metric != ReportMetric.ACTIVE_RESOLUTION:
        for ticket, resolved_at in rows:
            yield ticket, resolved_at, None
        return
    for batch in rows.partitions():
        history: dict[UUID, list[tuple[str, datetime]]] = defaultdict(list)
        for identifier, kind, timestamp in db.execute(
            select(
                DomainEvent.aggregate_id,
                DomainEvent.event_type,
                DomainEvent.occurred_at,
            )
            .where(
                DomainEvent.aggregate_type == "ticket",
                DomainEvent.aggregate_id.in_([ticket.id for ticket, _ in batch]),
                DomainEvent.event_type.in_(STOP_EVENTS | RESUME_EVENTS),
                DomainEvent.occurred_at <= now,
            )
            .order_by(
                DomainEvent.occurred_at, DomainEvent.aggregate_version, DomainEvent.id
            )
        ):
            history[identifier].append((kind, timestamp))
        for ticket, resolved_at in batch:
            assert resolved_at is not None
            yield (
                ticket,
                resolved_at,
                active_resolution_seconds(ticket, resolved_at, history[ticket.id]),
            )


def ticket_report(
    db: Session, actor: Account, filters: ReportFilters, now: datetime
) -> TicketMetricReport:
    require_management(actor)
    metric = filters.metric_id
    if metric == ReportMetric.WARRANTY or filters.warranty_bucket is not None:
        raise TicketCommandRejected(422, "INVALID_REPORT_FILTER")
    window = None if metric in QUEUE_METRICS else report_window(filters, now)
    if filters.day is not None and (
        metric not in DAILY_METRICS
        or window is None
        or not window.from_date <= filters.day <= window.to_date
    ):
        raise TicketCommandRejected(422, "INVALID_REPORT_DAY")
    access = TicketAccess.resolve(db, actor)
    latest_resolution = (
        select(func.max(DomainEvent.occurred_at))
        .where(
            DomainEvent.aggregate_type == "ticket",
            DomainEvent.aggregate_id == Ticket.id,
            DomainEvent.event_type == "ticket.resolved",
            DomainEvent.occurred_at <= now,
        )
        .correlate(Ticket)
        .scalar_subquery()
    )
    query = select(Ticket, latest_resolution.label("latest_resolved_at")).where(
        access.predicate(), Ticket.created_at <= now
    )
    if filters.team_id is not None:
        query = query.where(Ticket.team_id == filters.team_id)
    if filters.state is not None:
        query = query.where(Ticket.status == filters.state.value)
    if filters.priority is not None:
        query = query.where(Ticket.priority == filters.priority)
    if filters.assignee == "unassigned":
        query = query.where(Ticket.assignee_id.is_(None))
    elif filters.assignee is not None:
        query = query.where(Ticket.assignee_id == filters.assignee)
    if window is None:
        query = query.where(Ticket.status.in_(UNFINISHED_TICKETS))
    else:
        date_column = (
            latest_resolution if metric in RESOLUTION_METRICS else Ticket.created_at
        )
        start_at, end_before = window.start_at, window.end_before
        if filters.day is not None:
            start_at = datetime.combine(filters.day, time.min, BUSINESS_ZONE)
            end_before = start_at + timedelta(days=1)
        query = query.where(date_column >= start_at, date_column < end_before)
    if metric in (ReportMetric.SLA_RISK, ReportMetric.SLA_BREACH):
        level = "AT_RISK" if metric == ReportMetric.SLA_RISK else "BREACHED"
        query = query.where(unfinished_pressure(now) == level)
    if metric == ReportMetric.UNASSIGNED:
        query = query.where(Ticket.assignee_id.is_(None))
    if metric == ReportMetric.HISTORICAL_BREACH:
        query = query.where(
            select(TicketSLABreach.ticket_id)
            .where(
                TicketSLABreach.ticket_id == Ticket.id,
                TicketSLABreach.detected_at <= now,
            )
            .exists()
        )

    result = TicketMetricReport(
        as_of=now,
        filters=filters,
        window=window,
        items=[],
        total=0,
    )
    day_counts: Counter[str] = Counter()
    if window is not None and metric in DAILY_METRICS:
        day_counts.update(
            {
                (window.from_date + timedelta(days=offset)).isoformat(): 0
                for offset in range((window.to_date - window.from_date).days + 1)
                if filters.day is None
                or filters.day == window.from_date + timedelta(days=offset)
            }
        )
    # Report routes run inside REPEATABLE READ. Aggregate over the full
    # filtered population before fetching only the requested detail page.
    if metric in DAILY_METRICS:
        event_time = (
            latest_resolution if metric == ReportMetric.RESOLVED else Ticket.created_at
        )
        local_day = func.date(func.timezone(BUSINESS_ZONE.key, event_time))
        for day, count in db.execute(
            query.with_only_columns(local_day, func.count(Ticket.id)).group_by(
                local_day
            )
        ):
            day_counts[day.isoformat()] = count
        result.days = buckets(day_counts)
        result.total = sum(day_counts.values())
    if metric == ReportMetric.COHORT:
        states: Counter[str] = Counter()
        priorities: Counter[str] = Counter()
        teams: Counter[str] = Counter()
        groups = query.with_only_columns(
            Ticket.status, Ticket.priority, Ticket.team_id, func.count(Ticket.id)
        ).group_by(Ticket.status, Ticket.priority, Ticket.team_id)
        for state, priority, team, count in db.execute(groups):
            states[state] += count
            priorities[priority] += count
            teams[str(team)] += count
        result.groups = TicketCohortGroups(
            state=buckets(states), priority=buckets(priorities), team=buckets(teams)
        )
        result.total = sum(states.values())
    if metric == ReportMetric.WORKLOAD:
        loads = (
            query.with_only_columns(
                Ticket.assignee_id,
                func.count(Ticket.id),
                func.count().filter(Ticket.status == "In Progress"),
                func.count().filter(Ticket.status == "Pending"),
                func.count().filter(unfinished_pressure(now) == "BREACHED"),
            )
            .group_by(Ticket.assignee_id)
            .order_by(Ticket.assignee_id.asc().nulls_first())
        )
        result.workload = [
            WorkloadBucket(
                assignee_id=key,
                total=count,
                in_progress=active,
                pending=pending,
                overdue=overdue,
            )
            for key, count, active, pending, overdue in db.execute(loads)
        ]
        result.total = sum(item.total for item in result.workload)
    offset = (filters.page - 1) * filters.page_size
    # These metrics need no per-ticket aggregation. Keep the correlated
    # resolution lookup on the visible page only, including on deep pages.
    page_only = metric in {
        ReportMetric.UNFINISHED,
        ReportMetric.UNASSIGNED,
        ReportMetric.HISTORICAL_BREACH,
        ReportMetric.SLA_RISK,
        ReportMetric.SLA_BREACH,
    }
    if page_only:
        # One statement keeps the count and page on the same snapshot.
        # The left join preserves total even for pages beyond the last row.
        if metric in (ReportMetric.SLA_RISK, ReportMetric.SLA_BREACH):
            # The SLA predicate depends on the current clock and JSON budget.
            # Share its result between the page and count scans.
            matched = (
                query.with_only_columns(Ticket.id, Ticket.created_at)
                .cte("matched")
                .prefix_with("MATERIALIZED")
            )
            totals = select(func.count().label("total")).select_from(matched).subquery()
            visible = (
                select(matched.c.id)
                .order_by(matched.c.created_at.desc(), matched.c.id)
                .offset(offset)
                .limit(filters.page_size)
                .subquery()
            )
        else:
            totals = query.with_only_columns(
                func.count(Ticket.id).label("total")
            ).subquery()
            visible = (
                query.with_only_columns(Ticket.id)
                .order_by(Ticket.created_at.desc(), Ticket.id)
                .offset(offset)
                .limit(filters.page_size)
                .subquery()
            )
        statement = (
            select(totals.c.total, Ticket, latest_resolution)
            .select_from(totals)
            .outerjoin(visible, true())
            .outerjoin(Ticket, Ticket.id == visible.c.id)
            .order_by(Ticket.created_at.desc(), Ticket.id)
        )
        for total, item, latest in db.execute(statement):
            result.total = total
            if item is not None:
                result.items.append(
                    ReportTicket(
                        **dashboard_ticket(item).model_dump(),
                        team_id=item.team_id,
                        assignee_id=item.assignee_id,
                        created_at=item.created_at,
                        latest_resolved_at=latest,
                        active_resolution_seconds=None,
                    )
                )
        return result
    needs_history = metric == ReportMetric.ACTIVE_RESOLUTION
    if not needs_history:
        query = query.offset(offset).limit(filters.page_size)
    duration_total = 0
    samples = 0
    for ticket, resolved_at, active_seconds in report_rows(
        db, query.order_by(Ticket.created_at.desc(), Ticket.id), metric, now
    ):
        if active_seconds is not None:
            duration_total += active_seconds
            samples += 1
        if not needs_history or offset <= result.total < offset + filters.page_size:
            result.items.append(
                ReportTicket(
                    **dashboard_ticket(ticket).model_dump(),
                    team_id=ticket.team_id,
                    assignee_id=ticket.assignee_id,
                    created_at=ticket.created_at,
                    latest_resolved_at=resolved_at,
                    active_resolution_seconds=active_seconds,
                )
            )
        if needs_history:
            result.total += 1
    if needs_history:
        result.sample_count = samples
        result.mean_active_seconds = duration_total / samples if samples else None
    return result
