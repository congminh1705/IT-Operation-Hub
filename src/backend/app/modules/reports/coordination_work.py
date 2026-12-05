"""Work, schedule and capacity facts for the coordination report."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from app.modules.auth.models import Account
from app.modules.organization.models import Team, TeamMember
from app.modules.reports.tickets import ReportWindow
from app.modules.tickets.models import Ticket
from app.modules.work_management.allocation import TERMINAL, minutes
from app.modules.work_management.models import (
    PlanCarryover,
    PlanVersion,
    TaskAllocation,
    TaskDependency,
    WorkTask,
)
from app.modules.workforce.calendar import period_availability
from app.modules.workforce.models import WorkforceSkills


class WorkFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    ticket_id: UUID
    effective_plan_id: UUID
    team_id: UUID
    status: str
    assignee_id: UUID | None
    remaining_minutes: int
    ends_at: datetime
    risk_reasons: list[str]


class CapacityFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: UUID
    local_date: date
    capacity_minutes: int | None
    allocated_minutes: int
    free_minutes: int | None


class CapacitySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    known_capacity_minutes: int
    allocated_minutes: int
    free_minutes: int | None
    unknown_days: int
    unallocated_tasks: int
    unallocated_minutes: int


def effective_tasks(
    db: Session, team_ids: frozenset[UUID]
) -> list[tuple[WorkTask, UUID, UUID]]:
    plan = aliased(PlanVersion)
    carried = (
        select(PlanCarryover.task_id)
        .where(
            PlanCarryover.task_id == WorkTask.id,
            PlanCarryover.plan_version_id == plan.id,
        )
        .correlate(WorkTask, plan)
        .exists()
    )
    return [
        (task, ticket_id, plan_id)
        for task, ticket_id, plan_id in db.execute(
            select(WorkTask, Ticket.id, plan.id)
            .join(PlanVersion, PlanVersion.id == WorkTask.plan_version_id)
            .join(Ticket, Ticket.id == PlanVersion.ticket_id)
            .join(plan, (plan.ticket_id == Ticket.id) & (plan.state == "Effective"))
            .where(
                Ticket.team_id.in_(team_ids),
                WorkTask.team_id == Ticket.team_id,
                WorkTask.status.not_in(TERMINAL),
                or_(WorkTask.plan_version_id == plan.id, carried),
            )
            .order_by(WorkTask.ends_at, WorkTask.id)
        )
    ]


def work_facts(
    db: Session,
    team_ids: frozenset[UUID],
    now: datetime,
) -> list[WorkFact]:
    work = effective_tasks(db, team_ids)
    predecessors: dict[UUID, list[tuple[str, datetime]]] = defaultdict(list)
    predecessor = aliased(WorkTask)
    for task_id, status, ends_at in db.execute(
        select(TaskDependency.task_id, predecessor.status, predecessor.ends_at)
        .join(predecessor, predecessor.id == TaskDependency.predecessor_id)
        .where(
            TaskDependency.task_id.in_([task.id for task, _, _ in work]),
            predecessor.status != "Done",
        )
    ):
        predecessors[task_id].append((status, ends_at))
    facts = []
    for task, ticket_id, plan_id in work:
        reasons = []
        if task.status == "Blocked":
            reasons.append("BLOCKED")
        if task.ends_at < now:
            reasons.append("OVERDUE")
        if any(
            state == "Cancelled"
            or max(now, deadline, task.starts_at)
            + timedelta(minutes=task.remaining_minutes)
            > task.ends_at
            for state, deadline in predecessors[task.id]
        ):
            reasons.append("PREDECESSOR_WINDOW_RISK")
        facts.append(
            WorkFact(
                id=task.id,
                ticket_id=ticket_id,
                effective_plan_id=plan_id,
                team_id=task.team_id,
                status=task.status,
                assignee_id=task.assignee_id,
                remaining_minutes=task.remaining_minutes,
                ends_at=task.ends_at,
                risk_reasons=reasons,
            )
        )
    return facts


def capacity_facts(
    db: Session,
    selected: frozenset[UUID],
    visible: frozenset[UUID],
    window: ReportWindow,
) -> tuple[list[CapacityFact], CapacitySummary]:
    work = effective_tasks(db, visible)
    task_ids = {task.id for task, _, _ in work}
    current_slots = list(
        db.scalars(
            select(TaskAllocation).where(
                TaskAllocation.task_id.in_(task_ids),
                TaskAllocation.released_at.is_(None),
            )
        )
    )
    total_by_task: dict[UUID, int] = defaultdict(int)
    load_by_day: dict[tuple[UUID, date], int] = defaultdict(int)
    for slot in current_slots:
        length = minutes(slot)
        total_by_task[slot.task_id] += length
        if window.from_date <= slot.local_date <= window.to_date:
            load_by_day[slot.account_id, slot.local_date] += length

    foreign_membership = (
        select(TeamMember.team_id)
        .join(Team, Team.id == TeamMember.team_id)
        .where(
            TeamMember.account_id == Account.id,
            TeamMember.active.is_(True),
            Team.active.is_(True),
            TeamMember.team_id.not_in(visible),
        )
        .correlate(Account)
        .exists()
    )
    staff = db.execute(
        select(Account.id, WorkforceSkills.version)
        .join(TeamMember, TeamMember.account_id == Account.id)
        .outerjoin(WorkforceSkills, WorkforceSkills.account_id == Account.id)
        .where(
            Account.active.is_(True),
            Account.role.in_(("TECHNICIAN", "IT_MANAGER", "ADMIN")),
            TeamMember.active.is_(True),
            TeamMember.team_id.in_(selected),
            ~foreign_membership,
        )
        .distinct()
        .order_by(Account.id)
    )
    days = (window.to_date - window.from_date).days + 1
    result = []
    for account_id, version in staff:
        availability = (
            {
                entry.local_date: entry.capacity_minutes
                for entry in period_availability(
                    db,
                    account_id,
                    version,
                    window.from_date,
                    window.to_date,
                )
            }
            if version is not None
            else {}
        )
        for offset in range(days):
            local_date = window.from_date + timedelta(days=offset)
            capacity = availability.get(local_date)
            allocated = load_by_day[account_id, local_date]
            result.append(
                CapacityFact(
                    account_id=account_id,
                    local_date=local_date,
                    capacity_minutes=capacity,
                    allocated_minutes=allocated,
                    free_minutes=None if capacity is None else capacity - allocated,
                )
            )

    missing = [
        task.remaining_minutes - total_by_task[task.id]
        for task, _, _ in work
        if task.team_id in selected
        and task.starts_at < window.end_before
        and task.ends_at > window.start_at
        and task.remaining_minutes > total_by_task[task.id]
    ]
    known_capacity = sum(row.capacity_minutes or 0 for row in result)
    allocated = sum(row.allocated_minutes for row in result)
    unknown = sum(row.capacity_minutes is None for row in result)
    return result, CapacitySummary(
        known_capacity_minutes=known_capacity,
        allocated_minutes=allocated,
        free_minutes=None if unknown or not result else known_capacity - allocated,
        unknown_days=unknown,
        unallocated_tasks=len(missing),
        unallocated_minutes=sum(missing),
    )
