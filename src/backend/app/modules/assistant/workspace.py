"""Role-scoped workspace reads remain available independently of private chat."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.auth.models import Account
from app.modules.automation.approvals import (
    ApprovalPage,
    ApprovalView,
    list_approvals,
    scoped,
    view,
)
from app.modules.automation.runs import RunView, RunViewPage, get_run, list_runs
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.tickets.read import TicketAccess
from app.modules.tickets.service import TicketStatus
from app.modules.work_management.allocation import TERMINAL
from app.modules.work_management.models import PlanVersion, WorkTask
from app.modules.work_management.service import TaskPage, list_tasks, task_query
from app.modules.workforce.calendar import Interval

from .surfaces import AssistantSurface, Panel, layout


class WorkspaceTicketProgress(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    status: TicketStatus
    version: int


class RequesterWorkspaceActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["REQUESTER"] = "REQUESTER"
    ticket: WorkspaceTicketProgress | None


class SpecialistWorkspaceActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["TECHNICIAN"] = "TECHNICIAN"
    tasks: TaskPage


class ManagementWorkspaceActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["MANAGEMENT"] = "MANAGEMENT"
    tasks: TaskPage
    runs: RunViewPage
    approvals: ApprovalPage


type WorkspaceActivity = (
    RequesterWorkspaceActivity
    | SpecialistWorkspaceActivity
    | ManagementWorkspaceActivity
)


def workspace_activity(
    db: Session,
    actor: Account,
    page: int,
    page_size: int,
    ticket_id: UUID | None,
) -> WorkspaceActivity:
    if actor.role == "REQUESTER":
        if ticket_id is None:
            return RequesterWorkspaceActivity(ticket=None)
        access = TicketAccess.resolve(db, actor)
        ticket = db.execute(
            select(Ticket.id, Ticket.status, Ticket.version).where(
                Ticket.id == ticket_id, access.predicate()
            )
        ).one_or_none()
        if ticket is None:
            raise TicketCommandRejected(404, "NOT_FOUND")
        return RequesterWorkspaceActivity(
            ticket=WorkspaceTicketProgress(
                id=ticket.id, status=TicketStatus(ticket.status), version=ticket.version
            )
        )
    if ticket_id is not None:
        raise TicketCommandRejected(422, "INVALID_INPUT")
    if actor.role == "TECHNICIAN":
        return SpecialistWorkspaceActivity(
            tasks=list_tasks(db, actor, page, page_size, "mine", None)
        )
    if actor.role in MANAGEMENT:
        return ManagementWorkspaceActivity(
            tasks=list_tasks(db, actor, page, page_size, None, None),
            runs=list_runs(db, actor, page, page_size),
            approvals=list_approvals(db, actor, page, page_size),
        )
    raise TicketCommandRejected(403, "FORBIDDEN")


type WorkspaceStepState = Literal[
    "COMMITTED", "CURRENT", "FUTURE", "FAILED", "UNKNOWN", "NOT_APPLIED"
]


class WorkspaceRunStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: Literal["trigger", "evaluation", "proposal", "decision", "effect", "monitor"]
    state: WorkspaceStepState


class WorkspaceException(ApprovalView):
    ticket_id: UUID
    task_id: UUID
    proposed_slots: tuple[Interval, ...]
    visible_open_tasks: int | None = None
    visible_remaining_minutes: int | None = None


class WorkspaceRunDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: RunView
    steps: list[WorkspaceRunStep]
    exceptions: list[WorkspaceException]
    surface: AssistantSurface | None = None


def effect_state(
    run: RunView, exceptions: list[WorkspaceException]
) -> WorkspaceStepState:
    if run.status == "Failed":
        return "FAILED"
    if run.status != "Processed":
        return "FUTURE"
    if any(
        proposal.decision_status == "Approved"
        and proposal.execution_status in {"Pending", "Running"}
        for proposal in exceptions
    ):
        return "CURRENT"
    if any(proposal.decision_status == "Pending" for proposal in exceptions):
        return "FUTURE"
    if any(
        proposal.execution_status in {"Failed", "Conflict"} for proposal in exceptions
    ):
        return "FAILED"
    if run.action_count != len(run.actions):
        return "UNKNOWN"

    statuses = {
        action.execution_status
        for action in run.actions
        if action.execution_status != "AwaitingApproval" or not exceptions
    }
    statuses.update(
        proposal.execution_status
        for proposal in exceptions
        if proposal.decision_status == "Approved"
    )
    if statuses == {"Succeeded"}:
        return "COMMITTED"
    if "Queued" in statuses or "AwaitingApproval" in statuses:
        return "CURRENT"
    if (
        not statuses
        and exceptions
        and all(
            proposal.decision_status in {"Rejected", "Expired", "Superseded"}
            for proposal in exceptions
        )
    ):
        return "NOT_APPLIED"
    return "UNKNOWN"


def workspace_run(db: Session, actor: Account, id: UUID) -> WorkspaceRunDetail:
    run = get_run(db, actor, id)
    exceptions = []
    for reference in run.approvals:
        proposal, snapshot = scoped(db, actor, reference.id)
        exceptions.append(
            WorkspaceException(
                **view(db, proposal, snapshot).model_dump(),
                ticket_id=snapshot.ticket.id,
                task_id=snapshot.task.id,
                proposed_slots=snapshot.proposed_slots,
            )
        )
    # One aggregate for the visible effective plans, independent of proposal history.
    people = {item.after.assignee_id for item in exceptions if item.after.assignee_id}
    if people:
        visible = (
            task_query(db, actor)
            .where(
                WorkTask.assignee_id.in_(people),
                WorkTask.status.not_in(TERMINAL),
                PlanVersion.state == "Effective",
            )
            .subquery()
        )
        loads = {
            person: (tasks, remaining)
            for person, tasks, remaining in db.execute(
                select(
                    visible.c.assignee_id,
                    func.count(),
                    func.sum(visible.c.remaining_minutes),
                ).group_by(visible.c.assignee_id)
            )
        }
        for item in exceptions:
            if item.after.assignee_id:
                item.visible_open_tasks, item.visible_remaining_minutes = loads.get(
                    item.after.assignee_id, (0, 0)
                )
    evaluation: WorkspaceStepState = "CURRENT"
    if run.status == "Processed":
        evaluation = "COMMITTED"
    elif run.status == "Failed":
        evaluation = "FAILED"
    steps = [WorkspaceRunStep(key="trigger", state="COMMITTED")]
    if exceptions:
        awaiting = any(proposal.decision_status == "Pending" for proposal in exceptions)
        steps.extend(
            [
                WorkspaceRunStep(key="proposal", state="COMMITTED"),
                WorkspaceRunStep(
                    key="decision", state="CURRENT" if awaiting else "COMMITTED"
                ),
            ]
        )
    else:
        steps.append(WorkspaceRunStep(key="evaluation", state=evaluation))
    effect = effect_state(run, exceptions)
    steps.extend(
        [
            WorkspaceRunStep(key="effect", state=effect),
            WorkspaceRunStep(
                key="monitor", state="UNKNOWN" if effect == "COMMITTED" else "FUTURE"
            ),
        ]
    )
    panels: list[tuple[str, Panel]] = [("Plan", "Plan")]
    for item in exceptions:
        panels.append((f"proposal-{item.id}", "Proposal"))
        if item.after_assignee_name or item.after_team_name:
            panels.append((f"candidate-{item.id}", "Candidate"))
    return WorkspaceRunDetail(
        run=run, steps=steps, exceptions=exceptions, surface=layout(str(run.id), panels)
    )
