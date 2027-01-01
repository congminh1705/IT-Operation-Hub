"""Technician dashboard projections from current team and work scopes."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, literal, or_, select, true, union_all
from sqlalchemy.orm import Session, aliased

from app.modules.auth.models import Account
from app.modules.sla.projection import Pressure
from app.modules.sla.queries import UNFINISHED_TICKETS, unfinished_pressure
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.dashboard import (
    DashboardPage,
    DashboardTicket,
    dashboard_ticket,
)
from app.modules.tickets.models import Ticket
from app.modules.tickets.read import TicketAccess
from app.modules.work_management.allocation import TERMINAL
from app.modules.work_management.models import PlanCarryover, PlanVersion, WorkTask
from app.modules.work_management.service import task_query


class TechnicianTicket(DashboardTicket):
    team_id: UUID
    sla_pressure: Pressure


class DashboardTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    ticket_id: UUID
    title: str
    status: str
    remaining_minutes: int
    ends_at: datetime
    version: int


class TechnicianDashboard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime
    assigned_tickets: DashboardPage[TechnicianTicket]
    unclaimed_tickets: DashboardPage[TechnicianTicket]
    sla_at_risk: DashboardPage[TechnicianTicket]
    sla_breached: DashboardPage[TechnicianTicket]
    assigned_tasks: DashboardPage[DashboardTask]


def assigned_task_page(
    db: Session, actor: Account, page: int, page_size: int
) -> DashboardPage[DashboardTask]:
    effective = aliased(PlanVersion)
    carried = (
        select(PlanCarryover.task_id)
        .join(effective, effective.id == PlanCarryover.plan_version_id)
        .where(
            PlanCarryover.task_id == WorkTask.id,
            effective.ticket_id == Ticket.id,
            effective.state == "Effective",
        )
        .correlate(WorkTask, Ticket)
        .exists()
    )
    scoped = (
        task_query(db, actor)
        .add_columns(PlanVersion.ticket_id)
        .where(
            WorkTask.assignee_id == actor.id,
            WorkTask.status.not_in(TERMINAL),
            Ticket.status.in_(UNFINISHED_TICKETS),
            or_(PlanVersion.state == "Effective", carried),
        )
    )
    total = db.scalar(select(func.count()).select_from(scoped.subquery())) or 0
    rows = db.execute(
        scoped.order_by(WorkTask.ends_at, WorkTask.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return DashboardPage[DashboardTask](
        items=[
            DashboardTask(
                id=task.id,
                ticket_id=ticket_id,
                title=task.title,
                status=task.status,
                remaining_minutes=task.remaining_minutes,
                ends_at=task.ends_at,
                version=task.version,
            )
            for task, ticket_id in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


def technician_dashboard(
    db: Session,
    actor: Account,
    now: datetime,
    assigned_page: int,
    unclaimed_page: int,
    risk_page: int,
    breach_page: int,
    task_page: int,
    page_size: int,
) -> TechnicianDashboard:
    if actor.role != "TECHNICIAN":
        raise TicketCommandRejected(403, "FORBIDDEN")
    assigned, unclaimed, risk, breach = (
        DashboardPage[TechnicianTicket](
            items=[], total=0, page=page, page_size=page_size
        )
        for page in (assigned_page, unclaimed_page, risk_page, breach_page)
    )
    access = TicketAccess.resolve(db, actor)
    # Classify each scoped ticket once. Only IDs from the four visible pages
    # are joined back to the ticket table, including overlapping populations.
    scoped = (
        select(
            Ticket.id,
            Ticket.created_at,
            Ticket.assignee_id,
            unfinished_pressure(now).label("pressure"),
        )
        .where(access.predicate("work"), Ticket.status.in_(UNFINISHED_TICKETS))
        .cte("scoped")
        .prefix_with("MATERIALIZED")
    )
    sections = (assigned, unclaimed, risk, breach)
    predicates = (
        scoped.c.assignee_id == actor.id,
        scoped.c.assignee_id.is_(None),
        scoped.c.pressure == "AT_RISK",
        scoped.c.pressure == "BREACHED",
    )
    parts = []
    for index, (section, condition) in enumerate(
        zip(sections, predicates, strict=True)
    ):
        visible = (
            select(scoped.c.id, scoped.c.pressure)
            .where(condition)
            .order_by(scoped.c.created_at.desc(), scoped.c.id)
            .offset((section.page - 1) * page_size)
            .limit(page_size)
            .subquery()
        )
        counts = (
            select(func.count().label("total"))
            .select_from(scoped)
            .where(condition)
            .subquery()
        )
        parts.append(
            select(
                literal(index).label("section"),
                counts.c.total,
                visible.c.id,
                visible.c.pressure,
            )
            .select_from(counts)
            .outerjoin(visible, true())
        )
    pages = union_all(*parts).subquery()
    statement = (
        select(pages.c.section, pages.c.total, pages.c.pressure, Ticket)
        .select_from(pages)
        .outerjoin(Ticket, Ticket.id == pages.c.id)
        .order_by(pages.c.section, Ticket.created_at.desc(), Ticket.id)
    )
    for key, total, level, ticket in db.execute(statement):
        section = sections[key]
        section.total = total
        if ticket is not None:
            section.items.append(
                TechnicianTicket(
                    **dashboard_ticket(ticket).model_dump(),
                    team_id=ticket.team_id,
                    sla_pressure=level,
                )
            )
    return TechnicianDashboard(
        as_of=now,
        assigned_tickets=assigned,
        unclaimed_tickets=unclaimed,
        sla_at_risk=risk,
        sla_breached=breach,
        assigned_tasks=assigned_task_page(db, actor, task_page, page_size),
    )
