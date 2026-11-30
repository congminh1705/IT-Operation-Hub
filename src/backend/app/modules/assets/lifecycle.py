from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import Actor, SafeFacts, Target, write_audit
from app.modules.assets.catalog import (
    MANAGEMENT,
    AssetAssignment,
    AssetTransitionReason,
)
from app.modules.assets.inventory import InventoryAsset
from app.modules.auth.models import Account
from app.modules.tickets.assignment import TicketCommandRejected


class AssetState(StrEnum):
    STOCK = "In Stock"
    IN_USE = "In Use"
    REPAIR = "Under Repair"
    RETIRED = "Retired"


class VersionedAssetCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)


class AssetIssue(VersionedAssetCommand):
    user_id: UUID
    notes: str | None = Field(default=None, max_length=1000)


class AssetReturn(VersionedAssetCommand):
    state: Literal["In Stock", "Under Repair"]


class AssetTransition(VersionedAssetCommand):
    state: Literal["In Stock", "In Use", "Under Repair", "Retired"]
    reason: str = Field(min_length=1, max_length=500)


def lock_asset(
    db: Session, actor: Account, asset_id: UUID, version: int
) -> InventoryAsset:
    if not actor.active or actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    asset = db.get(
        InventoryAsset, asset_id, with_for_update=True, populate_existing=True
    )
    if asset is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    if asset.version != version:
        raise TicketCommandRejected(409, "VERSION_CONFLICT")
    return asset


def current_assignment(db: Session, asset_id: UUID) -> AssetAssignment | None:
    return db.scalar(
        select(AssetAssignment).where(
            AssetAssignment.asset_id == asset_id, AssetAssignment.returned_at.is_(None)
        )
    )


def record_state(
    db: Session,
    actor: Account,
    asset: InventoryAsset,
    state: str,
    action: str,
    clock: Clock,
) -> CommandResult:
    previous = AssetState(asset.state)
    asset.state = state
    asset.version += 1
    write_audit(
        db,
        actor=Actor("user", actor.id),
        action=action,
        target=Target("inventory_asset", asset.id),
        before=SafeFacts(version=asset.version - 1, status=previous),
        after=SafeFacts(
            version=asset.version,
            status=AssetState(state),
            reason_provided=action == "asset.transitioned",
        ),
        clock=clock,
    )
    return CommandResult(asset.id, asset.version)


def issue_asset(
    db: Session, actor: Account, asset_id: UUID, body: AssetIssue, clock: Clock
) -> CommandResult:
    asset = lock_asset(db, actor, asset_id, body.expected_version)
    if asset.state != "In Stock" or current_assignment(db, asset_id) is not None:
        raise TicketCommandRejected(409, "ASSET_NOT_AVAILABLE")
    recipient = db.get(
        Account, body.user_id, with_for_update=True, populate_existing=True
    )
    if recipient is None or not recipient.active:
        raise TicketCommandRejected(422, "ASSET_RECIPIENT_INELIGIBLE")
    assignment = AssetAssignment(
        id=uuid4(),
        asset_id=asset.id,
        holder_id=recipient.id,
        assigned_at=read_utc(clock),
        issued_by=actor.id,
        department_at_issue_id=recipient.department_id,
        notes=body.notes,
    )
    db.add(assignment)
    return record_state(db, actor, asset, "In Use", "asset.issued", clock)


def return_asset(
    db: Session, actor: Account, asset_id: UUID, body: AssetReturn, clock: Clock
) -> CommandResult:
    asset = lock_asset(db, actor, asset_id, body.expected_version)
    assignment = current_assignment(db, asset_id)
    if assignment is None or asset.state not in ("In Use", "Under Repair"):
        raise TicketCommandRejected(409, "ASSET_NOT_ASSIGNED")
    assignment.returned_at = read_utc(clock)
    return record_state(db, actor, asset, body.state, "asset.returned", clock)


def transition_asset(
    db: Session, actor: Account, asset_id: UUID, body: AssetTransition, clock: Clock
) -> CommandResult:
    asset = lock_asset(db, actor, asset_id, body.expected_version)
    reason = body.reason.strip()
    if not reason:
        raise TicketCommandRejected(422, "ASSET_REASON_REQUIRED")
    assignment = current_assignment(db, asset_id)
    allowed = {
        "In Stock": {"Under Repair", "Retired"},
        "In Use": {"Under Repair"},
        "Under Repair": {"In Use"} if assignment else {"In Stock", "Retired"},
        "Retired": set(),
    }
    if body.state not in allowed[asset.state] or (
        assignment and body.state in ("In Stock", "Retired")
    ):
        raise TicketCommandRejected(409, "ASSET_TRANSITION_DENIED")
    result = record_state(db, actor, asset, body.state, "asset.transitioned", clock)
    db.add(
        AssetTransitionReason(
            asset_id=asset_id,
            version=result.version,
            reason=reason,
        )
    )
    return result
