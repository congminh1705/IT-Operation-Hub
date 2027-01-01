"""Read-only, role-scoped assistant tools. Persist intent and filters only."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from app.modules.assets.catalog import own_asset, visible_asset
from app.modules.assets.inventory import InventoryAsset
from app.modules.auth.models import Account
from app.modules.automation.approvals import list_approvals
from app.modules.automation.policies import list_policies
from app.modules.organization.containment import WorkAccessHold
from app.modules.reports.coordination import coordination_scope
from app.modules.reports.coordination_work import capacity_facts
from app.modules.reports.tickets import ReportPeriodFilters, report_window
from app.modules.sla.projection import clock_values
from app.modules.sla.queries import UNFINISHED_TICKETS, unfinished_pressure
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.categories import TicketCategory
from app.modules.tickets.models import Ticket
from app.modules.tickets.read import TicketAccess
from app.modules.work_management.allocation import TERMINAL
from app.modules.work_management.models import PlanVersion, TaskDependency, WorkTask
from app.modules.work_management.service import TaskView, task_query, task_views
from app.modules.workforce.calendar import BUSINESS_ZONE

from .intents import normalize


class BusinessRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    label: str
    detail: str
    value: int | None = None
    priority: str | None = None
    pressure: str | None = None
    response_remaining_seconds: int | None = None
    resolution_remaining_seconds: int | None = None
    resolution_paused: bool = False


class BusinessCard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal[
        "SlaOverview",
        "TaskQueue",
        "TicketList",
        "AssetList",
        "ApprovalList",
        "Workload",
        "Dispatch",
        "AdminSummary",
    ]
    at: datetime
    title: str
    total: int = 0
    scope: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    categories: list[BusinessRow] = Field(default_factory=list)
    rows: list[BusinessRow] = Field(default_factory=list)
    tasks: list[TaskView] = Field(default_factory=list)


def ticket_row(t: Ticket, pressure: str | None = None) -> BusinessRow:
    return BusinessRow(
        id=t.id, label=t.code, detail=t.title, priority=t.priority, pressure=pressure
    )


def business_card(
    db: Session, actor: Account, args: list[str | int], now: datetime
) -> BusinessCard:
    intent, term = map(str, args)
    manager = actor.role in MANAGEMENT
    if (
        not actor.active
        or (intent in {"sla", "dispatch", "load", "approvals"} and not manager)
        or (intent == "next" and actor.role == "REQUESTER")
    ):
        raise TicketCommandRejected(403, "FORBIDDEN")
    if intent == "admin":
        if actor.role != "ADMIN":
            raise TicketCommandRejected(403, "FORBIDDEN")
        active = func.count().filter(Account.active.is_(True))
        total, enabled = db.execute(select(func.count(Account.id), active)).one()
        policies = list_policies(db, actor, 1, 1, lambda: now)
        return BusinessCard(
            kind="AdminSummary",
            title="Tổng quan quản trị",
            at=now,
            total=total,
            counts={
                "active": enabled,
                "inactive": total - enabled,
                "policies": policies.total,
            },
        )
    if intent == "assets":
        today = now.astimezone(BUSINESS_ZONE).date()
        expiry = InventoryAsset.warranty_expiry
        state = case(
            (expiry.is_(None), "unknown"), (expiry >= today, "valid"), else_="expired"
        )
        query = select(InventoryAsset.id, InventoryAsset.code, state).where(
            own_asset(actor), visible_asset(db, actor)
        )
        if term:
            query = query.where(state == term)
        labels = {
            "unknown": "Chưa có dữ liệu bảo hành",
            "valid": "Còn bảo hành",
            "expired": "Đã hết bảo hành",
        }
        card = BusinessCard(
            kind="AssetList",
            title="Thiết bị đang được giao",
            scope=labels.get(term),
            total=db.scalar(select(func.count()).select_from(query.subquery())) or 0,
            at=now,
        )
        for identifier, code, status in db.execute(
            query.order_by(InventoryAsset.code, InventoryAsset.id).limit(8)
        ):
            card.rows.append(
                BusinessRow(id=identifier, label=code, detail=labels[status])
            )
        return card
    if intent in ("tickets", "overdue"):
        query = select(Ticket).where(
            TicketAccess.resolve(db, actor).predicate(),
            Ticket.requester_id == actor.id,
            Ticket.status.in_(UNFINISHED_TICKETS),
        )
        if term:
            query = query.where(Ticket.priority == term)
        if intent == "overdue":
            query = query.where(unfinished_pressure(now) == "BREACHED")
        return BusinessCard(
            kind="TicketList",
            scope=term or None,
            title="Yêu cầu quá hạn của bạn"
            if intent == "overdue"
            else "Yêu cầu chưa hoàn tất của bạn",
            at=now,
            total=db.scalar(select(func.count()).select_from(query.subquery())) or 0,
            rows=[
                ticket_row(t)
                for t in db.scalars(
                    query.order_by(Ticket.priority, Ticket.created_at, Ticket.id).limit(
                        8
                    )
                )
            ],
        )
    if intent == "approvals":
        approvals = list_approvals(db, actor, 1, 8, pending_only=True)
        return BusinessCard(
            kind="ApprovalList",
            title="Đề xuất chờ phê duyệt",
            at=now,
            total=approvals.total,
            rows=[
                BusinessRow(id=a.id, label="Đề xuất " + str(a.id)[:8], detail=a.impact)
                for a in approvals.items
            ],
        )
    tasks = (
        task_query(db, actor)
        .select_from(WorkTask)
        .where(
            PlanVersion.state == "Effective",
            WorkTask.status.not_in(TERMINAL),
            Ticket.status.in_(UNFINISHED_TICKETS),
            WorkTask.team_id == Ticket.team_id,
        )
    )
    if intent == "load":
        teams = coordination_scope(db, actor)
        today = now.astimezone(BUSINESS_ZONE).date()
        window = report_window(ReportPeriodFilters(from_date=today, to_date=today), now)
        staff, _ = capacity_facts(db, teams, teams, window)
        names = dict(
            db.execute(
                select(Account.id, Account.display_name).where(
                    Account.id.in_([person.account_id for person in staff])
                )
            ).all()
        )
        staff.sort(
            key=lambda p: (
                p.free_minutes is None,
                p.free_minutes or 0,
                str(p.account_id),
            )
        )
        over = sum(p.free_minutes is not None and p.free_minutes < 0 for p in staff)
        unknown = sum(p.free_minutes is None for p in staff)
        if term == "free":
            staff = [
                p for p in staff if p.free_minutes is not None and p.free_minutes > 0
            ]
            staff.reverse()
        elif term == "over":
            staff = [
                p for p in staff if p.free_minutes is not None and p.free_minutes < 0
            ]
        loads = []
        for person in staff[:8]:
            free = person.free_minutes
            detail = (
                "Chưa rõ công suất"
                if free is None
                else f"Vượt {abs(free)} phút"
                if free < 0
                else f"Còn {free} phút"
            )
            loads.append(
                BusinessRow(
                    id=person.account_id,
                    label=names[person.account_id],
                    detail=detail,
                    value=person.allocated_minutes,
                )
            )
        return BusinessCard(
            kind="Workload",
            title={
                "free": "Còn công suất hôm nay",
                "over": "Vượt công suất hôm nay",
            }.get(term, "Phân bổ công việc hôm nay"),
            scope=f"{over} người vượt công suất · {unknown} chưa đủ dữ liệu. Chỉ tính lịch đã phân bổ trong phạm vi nhóm được xem.",
            at=now,
            total=len(staff),
            rows=loads,
        )
    pressure = unfinished_pressure(now)
    if intent in ("sla", "dispatch"):
        filters = [
            TicketAccess.resolve(db, actor).predicate(),
            Ticket.status.in_(UNFINISHED_TICKETS),
            Ticket.created_at <= now,
        ]
        if term:
            hits = [
                c
                for c in db.scalars(select(TicketCategory))
                if normalize(c.name) == term or normalize(c.code) == term
            ]
            if not hits and term in {"network", "software", "hardware"}:
                alias = {
                    "network": "mang",
                    "software": "phan mem",
                    "hardware": "phan cung",
                }[term]
                hits = [
                    c
                    for c in db.scalars(select(TicketCategory))
                    if normalize(c.name) == alias
                ]
            if len(hits) != 1:
                raise TicketCommandRejected(422, "UNKNOWN_CATEGORY")
            filters.append(Ticket.category_id == hits[0].id)
        if intent == "sla":
            card = BusinessCard(
                kind="SlaOverview",
                title="Tổng quan SLA hiện tại",
                at=now,
                scope=hits[0].name if term else "Tất cả danh mục",
                counts={"BREACHED": 0, "AT_RISK": 0, "WITHIN_TARGET": 0},
            )
            grouped = (
                select(Ticket.category_id, pressure.label("level"), Ticket.priority)
                .where(*filters)
                .subquery()
            )
            buckets = db.execute(
                select(
                    TicketCategory.id,
                    TicketCategory.name,
                    grouped.c.level,
                    func.count(),
                )
                .join(grouped, TicketCategory.id == grouped.c.category_id)
                .group_by(TicketCategory.id, grouped.c.level)
                .order_by(func.count().desc(), TicketCategory.name, TicketCategory.id)
            )
            for cid, name, level, n in buckets:
                card.counts[level] += n
                card.total += n
                if level == "BREACHED":
                    card.categories.append(
                        BusinessRow(id=cid, label=name, detail="Quá hạn", value=n)
                    )
            card.rows = [
                ticket_row(t, "BREACHED")
                for t in db.scalars(
                    select(Ticket)
                    .where(*filters, pressure == "BREACHED")
                    .order_by(Ticket.priority, Ticket.created_at, Ticket.id)
                    .limit(8)
                )
            ]
            return card
        tasks = tasks.where(
            *filters,
            pressure == "BREACHED",
            WorkTask.team_id.in_(coordination_scope(db, actor)),
            WorkTask.assignment_locked.is_(False),
            WorkTask.status.in_(("Ready", "To Do")),
        )
    elif intent == "next":
        if term in ("Ready", "In Progress"):
            tasks = tasks.where(WorkTask.status == term)
        elif term == "late":
            tasks = tasks.where(WorkTask.ends_at < now)
        elif term:
            tasks = tasks.where(Ticket.priority == term)
        tasks = tasks.where(
            WorkTask.assignee_id == actor.id,
            WorkTask.status.in_(("Ready", "In Progress")),
        )
    else:
        raise TicketCommandRejected(422, "UNSUPPORTED_INTENT")
    predecessor = aliased(WorkTask)
    pending = (
        select(TaskDependency.task_id)
        .join(predecessor, predecessor.id == TaskDependency.predecessor_id)
        .where(TaskDependency.task_id == WorkTask.id, predecessor.status != "Done")
        .exists()
    )
    held = (
        select(WorkAccessHold.id)
        .where(
            WorkAccessHold.released_at.is_(None),
            ((WorkAccessHold.kind == "task") & (WorkAccessHold.work_id == WorkTask.id))
            | (
                (WorkAccessHold.kind == "ticket")
                & (WorkAccessHold.work_id == Ticket.id)
            ),
        )
        .exists()
    )
    ranked = (
        tasks.where(~pending, ~held, WorkTask.remaining_minutes > 0)
        .add_columns(Ticket, pressure)
        .order_by(
            Ticket.priority,
            case((pressure == "BREACHED", 0), (pressure == "AT_RISK", 1), else_=2),
            WorkTask.ends_at,
            WorkTask.id,
        )
    )
    card = BusinessCard(
        kind="TaskQueue" if intent == "next" else "Dispatch",
        title="Công việc nên xử lý tiếp"
        if intent == "next"
        else "Đề xuất điều phối cho yêu cầu quá hạn",
        scope="Theo mức ưu tiên, tình trạng SLA và thời hạn công việc. Đã lọc các phụ thuộc chưa hoàn thành.",
        at=now,
    )
    selected = []
    for task, ticket, level in db.execute(ranked.limit(5)):
        selected.append(task)
        row = ticket_row(ticket, level)
        budget, response, resolution, response_state, resolution_state = clock_values(
            ticket, now
        )
        if response_state is None:
            row.response_remaining_seconds = budget.response_seconds - response
        row.resolution_remaining_seconds = budget.resolution_seconds - resolution
        row.resolution_paused = resolution_state == "paused"
        card.rows.append(row)
    card.tasks = task_views(db, selected) if selected else []
    card.total = len(selected)
    return card
