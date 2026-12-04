"""Personal dashboard projections from native ticket and asset populations."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.assets.catalog import own_asset
from app.modules.assets.inventory import InventoryAsset
from app.modules.auth.models import Account
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.tickets.read import TicketAccess


class DashboardTicket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    code: str
    title: str
    status: str
    priority: str
    version: int


class WaitingRequest(DashboardTicket):
    next_actions: tuple[Literal["REPLY", "ACCEPT", "REOPEN"], ...]


class DashboardAsset(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: UUID
    code: str
    asset_type: str
    state: str


class DashboardPage[Item](BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[Item]
    total: int
    page: int
    page_size: int


class RequesterDashboard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime
    waiting_requests: DashboardPage[WaitingRequest]
    assigned_assets: DashboardPage[DashboardAsset]


def dashboard_ticket(ticket: Ticket) -> DashboardTicket:
    return DashboardTicket(
        id=ticket.id,
        code=ticket.code,
        title=ticket.title,
        status=ticket.status,
        priority=ticket.priority,
        version=ticket.version,
    )


def requester_dashboard(
    db: Session,
    actor: Account,
    now: datetime,
    request_page: int,
    asset_page: int,
    page_size: int,
) -> RequesterDashboard:
    if actor.role != "REQUESTER":
        raise TicketCommandRejected(403, "FORBIDDEN")
    access = TicketAccess.resolve(db, actor)
    waiting = select(Ticket).where(
        access.predicate("mine"), Ticket.status.in_(("Pending", "Resolved"))
    )
    assets = select(InventoryAsset).where(own_asset(actor))
    request_count = db.scalar(select(func.count()).select_from(waiting.subquery())) or 0
    asset_count = db.scalar(select(func.count()).select_from(assets.subquery())) or 0
    tickets = db.scalars(
        waiting.order_by(Ticket.created_at.desc(), Ticket.id)
        .offset((request_page - 1) * page_size)
        .limit(page_size)
    )
    asset_rows = db.scalars(
        assets.order_by(InventoryAsset.code, InventoryAsset.id)
        .offset((asset_page - 1) * page_size)
        .limit(page_size)
    )
    return RequesterDashboard(
        as_of=now,
        waiting_requests=DashboardPage[WaitingRequest](
            items=[
                WaitingRequest(
                    **dashboard_ticket(ticket).model_dump(),
                    next_actions=("REPLY",)
                    if ticket.status == "Pending"
                    else ("ACCEPT", "REOPEN"),
                )
                for ticket in tickets
            ],
            total=request_count,
            page=request_page,
            page_size=page_size,
        ),
        assigned_assets=DashboardPage[DashboardAsset](
            items=[DashboardAsset.model_validate(asset) for asset in asset_rows],
            total=asset_count,
            page=asset_page,
            page_size=page_size,
        ),
    )
