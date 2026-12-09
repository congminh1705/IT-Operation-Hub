"""Persist synthetic assets and scope planning inventory to live team access."""

from datetime import date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    select,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import Actor, SafeFacts, Target, write_audit
from app.infrastructure.models import Base
from app.modules.auth.models import Account
from app.modules.automation.policies import authority
from app.modules.tickets.assignment import TicketCommandRejected

type SetupState = Literal["In Stock", "Under Repair", "Retired"]
type AssetKey = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_upper=True,
        min_length=1,
        max_length=80,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$",
    ),
]


class InventoryAsset(Base):
    __tablename__ = "inventory_asset"
    __table_args__ = (
        UniqueConstraint("code", name="uq_inventory_asset_code"),
        UniqueConstraint("serial", name="uq_inventory_asset_serial"),
        CheckConstraint(
            "state IN ('In Stock', 'In Use', 'Under Repair', 'Retired')",
            name="ck_inventory_setup_state",
        ),
        CheckConstraint(
            "version > 0 AND source_version > 0", name="ck_inventory_asset_versions"
        ),
        Index("ix_inventory_asset_team_type", "team_id", "asset_type"),
        CheckConstraint(
            "purchase_date <= warranty_expiry",
            name="ck_inventory_asset_metadata_dates",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    team_id: Mapped[UUID] = mapped_column(ForeignKey("org_team.id"))
    code: Mapped[str] = mapped_column(String(80))
    serial: Mapped[str | None] = mapped_column(String(80))
    asset_type: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(20))
    version: Mapped[int]
    source_ref: Mapped[str] = mapped_column(String(80))
    source_version: Mapped[int]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))
    purchase_date: Mapped[date | None]
    warranty_expiry: Mapped[date | None]


class InventoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_id: UUID
    code: AssetKey
    serial: AssetKey | None = None
    asset_type: AssetKey
    state: SetupState
    source_ref: AssetKey
    source_version: int = Field(ge=1, le=2_147_483_647, strict=True)
    purchase_date: date | None = None
    warranty_expiry: date | None = None

    @model_validator(mode="after")
    def validate_metadata_dates(self) -> Self:
        if (
            self.purchase_date is not None
            and self.warranty_expiry is not None
            and self.purchase_date > self.warranty_expiry
        ):
            raise ValueError("Purchase date must not follow warranty expiry")
        return self


class InventoryAssetView(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    team_id: UUID
    code: str
    serial: str | None
    asset_type: str
    state: str
    version: int
    source_ref: str
    source_version: int
    recorded_at: datetime
    purchase_date: date | None
    warranty_expiry: date | None


def require_inventory_scope(db: Session, actor: Account, team_id: UUID) -> None:
    current = db.get(Account, actor.id, populate_existing=True)
    if current is None or not authority(db, current, [team_id]):
        raise TicketCommandRejected(403, "INVENTORY_SCOPE_DENIED")


def create_inventory_asset(
    db: Session, actor: Account, body: InventoryCreate, clock: Clock
) -> CommandResult:
    require_inventory_scope(db, actor, body.team_id)
    now = read_utc(clock)
    asset = db.scalar(
        insert(InventoryAsset)
        .values(
            id=uuid4(),
            **body.model_dump(),
            version=1,
            recorded_at=now,
            recorded_by=actor.id,
        )
        .on_conflict_do_nothing()
        .returning(InventoryAsset.id)
    )
    if asset is None:
        raise TicketCommandRejected(409, "INVENTORY_IDENTIFIER_CONFLICT")
    write_audit(
        db,
        actor=Actor("user", actor.id),
        action="inventory.asset_recorded",
        target=Target("inventory_asset", asset),
        before=SafeFacts(),
        after=SafeFacts(version=1, team_id=body.team_id),
        clock=lambda: now,
    )
    return CommandResult(asset, 1)


def inventory_asset_view(
    db: Session, actor: Account, asset_id: UUID
) -> InventoryAssetView:
    asset = db.get(InventoryAsset, asset_id)
    if asset is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    require_inventory_scope(db, actor, asset.team_id)
    return InventoryAssetView.model_validate(asset)


def planning_assets(
    db: Session, actor: Account, team_id: UUID, asset_type: str
) -> tuple[InventoryAsset, ...]:
    """Only call inside an authorized server-side planning session."""
    require_inventory_scope(db, actor, team_id)
    return tuple(
        db.scalars(
            select(InventoryAsset)
            .where(
                InventoryAsset.team_id == team_id,
                InventoryAsset.asset_type == asset_type,
            )
            .order_by(InventoryAsset.id)
            .execution_options(populate_existing=True)
        )
    )
