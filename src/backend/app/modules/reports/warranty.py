"""Organization warranty projections using local calendar dates."""

from datetime import date, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.assets.catalog import visible_asset
from app.modules.assets.inventory import InventoryAsset
from app.modules.auth.models import Account
from app.modules.reports.tickets import ReportFilters, require_management
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.workforce.calendar import BUSINESS_ZONE


class WarrantyAsset(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: UUID
    code: str
    asset_type: str
    state: str
    team_id: UUID
    warranty_expiry: date | None


class WarrantyMetricReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime
    filters: ReportFilters
    today: date
    through: date
    timezone: str = BUSINESS_ZONE.key
    expiring_total: int
    expired_total: int
    unknown_total: int
    total: int
    items: list[WarrantyAsset]


def warranty_report(
    db: Session, actor: Account, filters: ReportFilters, now: datetime
) -> WarrantyMetricReport:
    require_management(actor)
    if any(
        value is not None
        for value in (
            filters.state,
            filters.priority,
            filters.assignee,
            filters.day,
        )
    ):
        raise TicketCommandRejected(422, "INVALID_REPORT_FILTER")
    today = now.astimezone(BUSINESS_ZONE).date()
    through = today + timedelta(days=30)
    filters = filters.model_copy(
        update={"warranty_bucket": filters.warranty_bucket or "EXPIRING"}
    )
    scope = [visible_asset(db, actor), InventoryAsset.state != "Retired"]
    if filters.team_id is not None:
        scope.append(InventoryAsset.team_id == filters.team_id)
    warranty = InventoryAsset.warranty_expiry
    populations = {
        "EXPIRING": warranty.between(today, through),
        "EXPIRED": warranty < today,
        "UNKNOWN": warranty.is_(None),
    }
    expiring, expired, unknown = db.execute(
        select(
            func.count(InventoryAsset.id).filter(populations["EXPIRING"]),
            func.count(InventoryAsset.id).filter(populations["EXPIRED"]),
            func.count(InventoryAsset.id).filter(populations["UNKNOWN"]),
        ).where(*scope)
    ).one()
    bucket = filters.warranty_bucket or "EXPIRING"
    rows = db.scalars(
        select(InventoryAsset)
        .where(*scope, populations[bucket])
        .order_by(warranty, InventoryAsset.code, InventoryAsset.id)
        .offset((filters.page - 1) * filters.page_size)
        .limit(filters.page_size)
    )
    counts = {"EXPIRING": expiring, "EXPIRED": expired, "UNKNOWN": unknown}
    return WarrantyMetricReport(
        as_of=now,
        filters=filters,
        today=today,
        through=through,
        expiring_total=expiring,
        expired_total=expired,
        unknown_total=unknown,
        total=counts[bucket],
        items=[WarrantyAsset.model_validate(row) for row in rows],
    )
