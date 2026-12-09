from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    false,
    func,
    or_,
    select,
    text,
    true,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import ColumnElement

from app.infrastructure.clock import Clock
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import Actor, SafeFacts, Target, write_audit
from app.infrastructure.models import Base
from app.modules.assets.inventory import AssetKey, InventoryAsset
from app.modules.auth.models import Account
from app.modules.organization.team_scope import effective_team_ids
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.tickets.read import TicketAccess, TicketPage
from app.modules.tickets.service import public_ticket

type AssetScope = Literal["own", "support", "catalog"]
type AssetType = Literal["LAPTOP", "DESKTOP", "MONITOR", "PRINTER", "NETWORK-DEVICE"]
MANAGEMENT = ("IT_MANAGER", "ADMIN")


class AssetAssignment(Base):
    __tablename__ = "asset_assignment"
    __table_args__ = (
        Index(
            "uq_asset_assignment_current",
            "asset_id",
            unique=True,
            postgresql_where=text("returned_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("inventory_asset.id"), index=True)
    holder_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"), index=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issued_by: Mapped[UUID | None] = mapped_column(ForeignKey("auth_account.id"))
    department_at_issue_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("org_department.id")
    )
    notes: Mapped[str | None] = mapped_column(String(1000))


class AssetTransitionReason(Base):
    __tablename__ = "asset_transition_reason"

    asset_id: Mapped[UUID] = mapped_column(
        ForeignKey("inventory_asset.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    reason: Mapped[str] = mapped_column(String(500))


class AssetTicketLink(Base):
    __tablename__ = "asset_ticket_link"

    asset_id: Mapped[UUID] = mapped_column(
        ForeignKey("inventory_asset.id"), primary_key=True
    )
    ticket_id: Mapped[UUID] = mapped_column(ForeignKey("ticket.id"), primary_key=True)


class AssetMetadataUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)
    code: AssetKey | None = None
    serial: AssetKey | None = None
    asset_type: AssetType | None = None
    purchase_date: date | None = None
    warranty_expiry: date | None = None


class AssetSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    code: str
    asset_type: str
    state: str


class AssetRecord(AssetSummary):
    serial: str | None
    team_id: UUID
    version: int
    purchase_date: date | None
    warranty_expiry: date | None


class AssetPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AssetRecord | AssetSummary]
    total: int
    page: int
    page_size: int


class AssignmentView(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    asset_id: UUID
    holder_id: UUID
    assigned_at: datetime
    returned_at: datetime | None
    holder_name: str | None = None


def assignment_view(db: Session, row: AssetAssignment) -> AssignmentView:
    view = AssignmentView.model_validate(row)
    holder = db.get(Account, row.holder_id)
    view.holder_name = holder.display_name if holder else None
    return view


class AssignmentPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AssignmentView]
    total: int
    page: int
    page_size: int


class AssetDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset: AssetRecord | AssetSummary
    current_assignment: AssignmentView | None
    assignment_history: list[AssignmentView]
    related_ticket_ids: list[UUID]


def own_asset(actor: Account) -> ColumnElement[bool]:
    return (
        select(AssetAssignment.id)
        .where(
            AssetAssignment.asset_id == InventoryAsset.id,
            AssetAssignment.holder_id == actor.id,
            AssetAssignment.returned_at.is_(None),
        )
        .exists()
    )


def support_asset(db: Session, actor: Account) -> ColumnElement[bool]:
    return (
        select(AssetTicketLink.ticket_id)
        .join(Ticket, Ticket.id == AssetTicketLink.ticket_id)
        .where(
            AssetTicketLink.asset_id == InventoryAsset.id,
            Ticket.team_id.in_(effective_team_ids(db, actor.id)),
        )
        .exists()
    )


def visible_asset(db: Session, actor: Account) -> ColumnElement[bool]:
    if not actor.active:
        return false()
    if actor.role in MANAGEMENT:
        return true()
    if actor.role == "REQUESTER":
        return own_asset(actor)
    if actor.role == "TECHNICIAN":
        return or_(own_asset(actor), support_asset(db, actor))
    return false()


def ticket_asset_scope(actor: Account) -> ColumnElement[bool]:
    if not actor.active:
        return false()
    if actor.role in MANAGEMENT:
        return InventoryAsset.state != "Retired"
    if actor.role in ("REQUESTER", "TECHNICIAN"):
        return own_asset(actor)
    return false()


def lock_ticket_asset(db: Session, actor_id: UUID, asset_id: UUID) -> None:
    actor = db.get(Account, actor_id, populate_existing=True)
    asset = db.get(
        InventoryAsset, asset_id, with_for_update=True, populate_existing=True
    )
    if (
        actor is None
        or asset is None
        or not db.scalar(
            select(InventoryAsset.id).where(
                InventoryAsset.id == asset_id, ticket_asset_scope(actor)
            )
        )
    ):
        raise TicketCommandRejected(404, "ASSET_NOT_FOUND")


def project_asset(actor: Account, asset: InventoryAsset) -> AssetRecord | AssetSummary:
    if actor.role == "REQUESTER":
        return AssetSummary.model_validate(asset)
    return AssetRecord.model_validate(asset)


def search_assets(
    db: Session,
    actor: Account,
    scope: AssetScope | None,
    q: str | None,
    page: int,
    page_size: int,
    *,
    ticket_picker: bool = False,
    state: str | None = None,
) -> AssetPage:
    predicate = ticket_asset_scope(actor) if ticket_picker else visible_asset(db, actor)
    query = select(InventoryAsset).where(predicate)
    if state is not None:
        query = query.where(InventoryAsset.state == state)
    if scope == "own":
        query = query.where(own_asset(actor))
    elif scope == "support" and actor.role not in MANAGEMENT:
        query = query.where(
            support_asset(db, actor) if actor.role == "TECHNICIAN" else false()
        )
    elif scope == "catalog" and actor.role not in MANAGEMENT:
        query = query.where(false())
    if q and (term := q.strip()):
        matches = [
            InventoryAsset.code.icontains(term, autoescape=True),
            InventoryAsset.asset_type.icontains(term, autoescape=True),
        ]
        if actor.role != "REQUESTER":
            matches.append(InventoryAsset.serial.icontains(term, autoescape=True))
        query = query.where(or_(*matches))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(InventoryAsset.code, InventoryAsset.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return AssetPage(
        items=[project_asset(actor, row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def require_visible_asset(
    db: Session, actor: Account, asset_id: UUID
) -> InventoryAsset:
    row = db.scalar(
        select(InventoryAsset).where(
            InventoryAsset.id == asset_id, visible_asset(db, actor)
        )
    )
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return row


def assignment_scope(
    db: Session, actor: Account, asset_id: UUID
) -> Select[AssetAssignment]:
    history = select(AssetAssignment).where(AssetAssignment.asset_id == asset_id)
    if actor.role == "REQUESTER":
        history = history.where(
            AssetAssignment.holder_id == actor.id, AssetAssignment.returned_at.is_(None)
        )
    elif actor.role == "TECHNICIAN" and not db.scalar(
        select(support_asset(db, actor))
        .select_from(InventoryAsset)
        .where(InventoryAsset.id == asset_id)
    ):
        history = history.where(AssetAssignment.holder_id == actor.id)
    return history


def asset_detail(db: Session, actor: Account, asset_id: UUID) -> AssetDetail:
    row = require_visible_asset(db, actor, asset_id)
    history = assignment_scope(db, actor, asset_id)
    assignments = [
        assignment_view(db, assignment)
        for assignment in db.scalars(
            history.order_by(AssetAssignment.assigned_at.desc(), AssetAssignment.id)
        )
    ]
    ticket_ids = db.scalars(
        select(Ticket.id)
        .join(AssetTicketLink, AssetTicketLink.ticket_id == Ticket.id)
        .where(
            AssetTicketLink.asset_id == asset_id,
            TicketAccess.resolve(db, actor).predicate(),
        )
        .order_by(Ticket.id)
    )
    return AssetDetail(
        asset=project_asset(actor, row),
        current_assignment=next(
            (item for item in assignments if item.returned_at is None), None
        ),
        assignment_history=assignments,
        related_ticket_ids=list(ticket_ids),
    )


def asset_assignments(
    db: Session, actor: Account, asset_id: UUID, page: int, page_size: int
) -> AssignmentPage:
    require_visible_asset(db, actor, asset_id)
    history = assignment_scope(db, actor, asset_id)
    total = db.scalar(select(func.count()).select_from(history.subquery())) or 0
    rows = db.scalars(
        history.order_by(AssetAssignment.assigned_at.desc(), AssetAssignment.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return AssignmentPage(
        items=[assignment_view(db, row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def asset_tickets(
    db: Session, actor: Account, asset_id: UUID, page: int, page_size: int
) -> TicketPage:
    require_visible_asset(db, actor, asset_id)
    access = TicketAccess.resolve(db, actor)
    query = (
        select(Ticket)
        .join(AssetTicketLink, AssetTicketLink.ticket_id == Ticket.id)
        .where(AssetTicketLink.asset_id == asset_id, access.predicate())
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Ticket.id).offset((page - 1) * page_size).limit(page_size)
    )
    return TicketPage(
        items=[public_ticket(row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


def update_asset_metadata(
    db: Session, actor: Account, asset_id: UUID, body: AssetMetadataUpdate, clock: Clock
) -> CommandResult:
    if not actor.active or actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    row = db.get(InventoryAsset, asset_id, with_for_update=True, populate_existing=True)
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    if row.version != body.expected_version:
        raise TicketCommandRejected(409, "VERSION_CONFLICT")
    values = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    if not values or any(
        key in values and values[key] is None for key in ("code", "asset_type")
    ):
        raise TicketCommandRejected(422, "INVALID_ASSET_METADATA")
    for key, value in values.items():
        setattr(row, key, value)
    if (
        row.purchase_date
        and row.warranty_expiry
        and row.purchase_date > row.warranty_expiry
    ):
        raise TicketCommandRejected(422, "INVALID_ASSET_DATES")
    row.version += 1
    try:
        db.flush()
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) in (
            "uq_inventory_asset_code",
            "uq_inventory_asset_serial",
        ):
            raise TicketCommandRejected(409, "INVENTORY_IDENTIFIER_CONFLICT") from exc
        raise
    write_audit(
        db,
        actor=Actor("user", actor.id),
        action="inventory.asset_metadata_updated",
        target=Target("inventory_asset", asset_id),
        before=SafeFacts(version=body.expected_version),
        after=SafeFacts(version=row.version),
        clock=clock,
    )
    return CommandResult(asset_id, row.version)
