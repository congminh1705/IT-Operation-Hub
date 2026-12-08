from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import Account
from app.modules.organization.containment import work_is_held
from app.modules.organization.models import TeamMember
from app.modules.organization.team_scope import effective_team_ids
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.allocation import TERMINAL, minutes
from app.modules.work_management.models import (
    PlanCarryover,
    PlanVersion,
    TaskAllocation,
    TaskDependency,
    WorkTask,
)
from app.modules.work_management.service import task_query
from app.modules.workforce.calendar import (
    BUSINESS_ZONE,
    Interval,
    available_slots,
    period_availability,
)
from app.modules.workforce.models import WorkforceSkills
from app.modules.workforce.skills import IT_ROLES, missing_task_skills

type WorkAction = Literal["general", "account_creation"]


class CandidateAllocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID
    display_name: str
    workforce_version: int
    allocations: list[Interval]


def eligible_candidate(
    db: Session, task: WorkTask, account: Account, action: WorkAction, now: datetime
) -> bool:
    roles = (
        ("ADMIN",)
        if action == "account_creation"
        else IT_ROLES
        if action == "general"
        else ()
    )
    return (
        account.active
        and account.role in roles
        and task.team_id in effective_team_ids(db, account.id)
        and not missing_task_skills(db, task.id, account.id, now)
    )


def propose_allocation(
    db: Session,
    task: WorkTask,
    account: Account,
    action: WorkAction,
    now: datetime,
) -> CandidateAllocation:
    """Read-only feasibility. Commit must revalidate the snapshot under existing locks."""
    if not eligible_candidate(db, task, account, action, now):
        raise TicketCommandRejected(409, "INELIGIBLE_CANDIDATE")
    if (
        task.assignment_locked
        or task.status not in ("To Do", "Ready")
        or task.remaining_minutes <= 0
    ):
        raise TicketCommandRejected(409, "ASSIGNMENT_UNAVAILABLE")
    predecessor = db.scalar(
        select(TaskDependency.predecessor_id)
        .join(WorkTask, WorkTask.id == TaskDependency.predecessor_id)
        .where(TaskDependency.task_id == task.id, WorkTask.status != "Done")
        .limit(1)
    )
    if predecessor is not None:
        raise TicketCommandRejected(409, "PREDECESSORS_INCOMPLETE")
    earliest = max(task.starts_at, now)
    if earliest.second or earliest.microsecond:
        earliest = earliest.replace(second=0, microsecond=0) + timedelta(minutes=1)
    if earliest >= task.ends_at:
        raise TicketCommandRejected(409, "DEADLINE_UNAVAILABLE")
    first = earliest.astimezone(BUSINESS_ZONE).date()
    last = (task.ends_at - timedelta(microseconds=1)).astimezone(BUSINESS_ZONE).date()
    aggregate = db.get(WorkforceSkills, account.id)
    if aggregate is None or (last - first).days >= 366:
        raise TicketCommandRejected(409, "UNKNOWN_CAPACITY")

    other_tasks = list(
        db.scalars(
            select(WorkTask).where(
                WorkTask.assignee_id == account.id,
                WorkTask.id != task.id,
                WorkTask.status.not_in(TERMINAL),
                WorkTask.remaining_minutes > 0,
                WorkTask.starts_at < task.ends_at,
                WorkTask.ends_at > earliest,
            )
        )
    )
    occupied = list(
        db.scalars(
            select(TaskAllocation)
            .join(WorkTask, WorkTask.id == TaskAllocation.task_id)
            .where(
                TaskAllocation.account_id == account.id,
                TaskAllocation.task_id != task.id,
                TaskAllocation.released_at.is_(None),
                WorkTask.status.not_in(TERMINAL),
            )
        )
    )
    totals: dict[UUID, int] = {}
    for slot in occupied:
        totals[slot.task_id] = totals.get(slot.task_id, 0) + minutes(slot)
    if any(totals.get(row.id, 0) != row.remaining_minutes for row in other_tasks):
        raise TicketCommandRejected(409, "UNALLOCATED_WORK")

    remaining = task.remaining_minutes
    allocations: list[Interval] = []
    unknown = False
    for day in period_availability(db, account.id, aggregate.version, first, last):
        if day.capacity_minutes is None:
            unknown = True
            continue
        reserved = [slot for slot in occupied if slot.local_date == day.local_date]
        budget = day.capacity_minutes - sum(map(minutes, reserved))
        windows = available_slots(
            day.slots,
            [
                Interval(starts_at=row.starts_at, ends_at=row.ends_at)
                for row in reserved
            ],
        )
        for window in windows:
            start, end = (
                max(earliest, window.starts_at),
                min(task.ends_at, window.ends_at),
            )
            take = min(budget, remaining, int((end - start).total_seconds()) // 60)
            if take <= 0:
                continue
            allocations.append(
                Interval(starts_at=start, ends_at=start + timedelta(minutes=take))
            )
            remaining -= take
            budget -= take
            if remaining == 0:
                return CandidateAllocation(
                    account_id=account.id,
                    display_name=account.display_name,
                    workforce_version=aggregate.version,
                    allocations=allocations,
                )
    raise TicketCommandRejected(
        409, "UNKNOWN_CAPACITY" if unknown else "INSUFFICIENT_CAPACITY"
    )


class CandidatePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_version: int
    candidates: list[CandidateAllocation]
    infeasible: dict[str, int]


def task_candidates(
    db: Session,
    actor: Account,
    task_id: UUID,
    action: WorkAction,
    now: datetime,
) -> CandidatePage:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    task = db.scalar(task_query(db, actor).where(WorkTask.id == task_id))
    if task is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    plan = db.get(PlanVersion, task.plan_version_id)
    assert plan is not None
    ticket = db.get(Ticket, plan.ticket_id)
    assert ticket is not None
    effective = db.scalar(
        select(PlanVersion.id).where(
            PlanVersion.ticket_id == ticket.id, PlanVersion.state == "Effective"
        )
    )
    carried = (
        effective is not None
        and db.get(PlanCarryover, (effective, task.id)) is not None
    )
    if (
        ticket.status in ("Closed", "Cancelled")
        or task.team_id != ticket.team_id
        or work_is_held(db, "task", task.id)
        or work_is_held(db, "ticket", ticket.id)
        or (plan.state in ("Superseded", "Cancelled") and not carried)
    ):
        raise TicketCommandRejected(409, "ASSIGNMENT_UNAVAILABLE")
    accounts = db.scalars(
        select(Account)
        .join(TeamMember, TeamMember.account_id == Account.id)
        .where(
            TeamMember.team_id == task.team_id,
            TeamMember.active.is_(True),
            Account.active.is_(True),
            Account.role.in_(IT_ROLES),
        )
        .order_by(Account.id)
    )
    candidates = []
    failures: dict[str, int] = {}
    for account in accounts:
        try:
            candidates.append(propose_allocation(db, task, account, action, now))
        except TicketCommandRejected as exc:
            failures[exc.code] = failures.get(exc.code, 0) + 1
    return CandidatePage(
        task_version=task.version, candidates=candidates, infeasible=failures
    )
