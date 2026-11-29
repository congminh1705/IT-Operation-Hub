"""Read-only inventory preview under PRE-03.03."""

import json
from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.modules.assets.inventory import (
    AssetKey,
    planning_assets,
    require_inventory_scope,
)
from app.modules.auth.models import Account
from app.modules.tickets.assignment import TicketCommandRejected


class PlanningInventoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_id: UUID
    asset_type: AssetKey
    requested_quantity: int = Field(ge=1, le=10000, strict=True)
    expected_snapshot: (
        Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None
    ) = None
    mode: Literal["PREVIEW", "RESERVE"] = "PREVIEW"


class PlanningInventoryView(BaseModel):
    team_id: UUID
    asset_type: str
    requested_quantity: int
    available_quantity: int | None
    shortage_quantity: int | None
    status: Literal["Available", "Shortage", "Unknown", "Stale"]
    source_snapshot: str | None
    observed_at: datetime
    clarification_required: bool


def preview_inventory(
    db: Session, actor: Account, body: PlanningInventoryRequest, clock: Clock
) -> PlanningInventoryView:
    if body.mode == "RESERVE":
        require_inventory_scope(db, actor, body.team_id)
        raise TicketCommandRejected(422, "INVENTORY_RESERVATION_UNSUPPORTED")
    assets = planning_assets(db, actor, body.team_id, body.asset_type)
    evidence = None
    available = None
    shortage = None
    status: Literal["Available", "Shortage", "Unknown", "Stale"] = "Unknown"
    if assets:
        # Expose an opaque source version, not a list of individual assets.
        facts = [
            (
                str(item.id),
                item.version,
                item.state,
                item.source_ref,
                item.source_version,
            )
            for item in assets
        ]
        evidence = sha256(json.dumps(facts, separators=(",", ":")).encode()).hexdigest()
        available = sum(item.state == "In Stock" for item in assets)
        shortage = max(body.requested_quantity - available, 0)
        status = "Shortage" if shortage else "Available"
    if body.expected_snapshot is not None and body.expected_snapshot != evidence:
        status = "Stale"
    return PlanningInventoryView(
        team_id=body.team_id,
        asset_type=body.asset_type,
        requested_quantity=body.requested_quantity,
        available_quantity=available,
        shortage_quantity=shortage,
        status=status,
        source_snapshot=evidence,
        observed_at=read_utc(clock),
        clarification_required=status != "Available",
    )
