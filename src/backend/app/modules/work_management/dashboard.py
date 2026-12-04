"""Technician dashboard projections from current team and work scopes."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.modules.auth.models import Account
from app.modules.sla.projection import project_sla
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

UNFINISHED_TICKETS = ("New", "Open", "In Progress", "Pending")
type Pressure = Literal["WITHIN_TARGET", "AT_RISK", "BREACHED"]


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


def sla_pressure(ticket: Ticket, now: datetime) -> Pressure:
    sla = project_sla(ticket, now)
    # A completed first-response clock cannot count toward current pressure.
    clocks = (
        (sla.resolution,)
        if sla.first_response_at is not None
        else (sla.response, sla.resolution)
    )
    if any(clock.threshold == 100 for clock in clocks):
        return "BREACHED"
    if any(clock.threshold == 80 for clock in clocks):
        return "AT_RISK"
    return "WITHIN_TARGET"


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
    rows = db.scalars(
        select(Ticket)
        .where(access.predicate("work"), Ticket.status.in_(UNFINISHED_TICKETS))
        .order_by(Ticket.created_at.desc(), Ticket.id)
        .execution_options(yield_per=250)
    )
    for ticket in rows:
        pressure = sla_pressure(ticket, now)
        sections = []
        if ticket.assignee_id == actor.id:
            sections.append(assigned)
        elif ticket.assignee_id is None:
            sections.append(unclaimed)
        if pressure == "AT_RISK":
            sections.append(risk)
        elif pressure == "BREACHED":
            sections.append(breach)
        for section in sections:
            offset = (section.page - 1) * page_size
            if offset <= section.total < offset + page_size:
                section.items.append(
                    TechnicianTicket(
                        **dashboard_ticket(ticket).model_dump(),
                        team_id=ticket.team_id,
                        sla_pressure=pressure,
                    )
                )
            section.total += 1
    return TechnicianDashboard(
        as_of=now,
        assigned_tickets=assigned,
        unclaimed_tickets=unclaimed,
        sla_at_risk=risk,
        sla_breached=breach,
        assigned_tasks=assigned_task_page(db, actor, task_page, page_size),
    )
