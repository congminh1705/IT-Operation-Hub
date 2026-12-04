"""Role-scoped workspace reads remain available independently of private chat."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import Account
from app.modules.automation.approvals import ApprovalPage, list_approvals
from app.modules.automation.runs import RunViewPage, list_runs
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.tickets.read import TicketAccess
from app.modules.tickets.service import TicketStatus
from app.modules.work_management.service import TaskPage, list_tasks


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
