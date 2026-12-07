"""Own inbox queries and re-authorized read receipts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.modules.auth.models import Account
from app.modules.notifications.service import Notification, visible
from app.modules.tickets.assignment import TicketCommandRejected


class NotificationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    type: str
    safe_summary: str
    resource_reference: str | None
    read_at: datetime | None


class NotificationViewPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[NotificationView]
    page: int = Field(ge=1, le=1_000_000)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)
    unread_count: int = Field(ge=0)


SUMMARIES = {
    "assignment": "Bạn có công việc được phân công.",
    "comment": "Yêu cầu có bình luận mới.",
    "internal_note": "Yêu cầu có ghi chú nội bộ mới.",
    "state": "Trạng thái yêu cầu đã thay đổi.",
    "sla": "Yêu cầu cần được kiểm tra thời hạn SLA.",
}


def project(db: Session, actor: Account, row: Notification) -> NotificationView:
    allowed = visible(db, actor, row.target_type, row.target_id, row.kind)
    return NotificationView(
        id=row.id,
        type=row.kind if allowed else "unavailable",
        safe_summary=SUMMARIES[row.kind] if allowed else "Nội dung không còn khả dụng.",
        resource_reference=f"/{row.target_type}s/{row.target_id}" if allowed else None,
        read_at=row.read_at,
    )


def list_notifications(
    db: Session, actor: Account, page: int, page_size: int, *, unread_only: bool = False
) -> NotificationViewPage:
    own = Notification.recipient_id == actor.id
    unread_filter = Notification.read_at.is_(None)
    unread = (
        db.scalar(
            select(func.count()).select_from(Notification).where(own, unread_filter)
        )
        or 0
    )
    total = (
        unread
        if unread_only
        else (db.scalar(select(func.count()).select_from(Notification).where(own)) or 0)
    )
    rows = db.scalars(
        select(Notification)
        .where(own, *([unread_filter] if unread_only else []))
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return NotificationViewPage(
        items=[project(db, actor, row) for row in rows],
        total=total,
        unread_count=unread,
        page=page,
        page_size=page_size,
    )


def own_notification(db: Session, actor: Account, identifier: UUID) -> Notification:
    row = db.scalar(
        select(Notification)
        .where(Notification.id == identifier, Notification.recipient_id == actor.id)
        .with_for_update()
    )
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return row


def mark_read(
    db: Session, actor: Account, identifier: UUID, clock: Clock
) -> CommandResult:
    row = own_notification(db, actor, identifier)
    if row.read_at is None:
        row.read_at = read_utc(clock)
    return CommandResult(row.id, 1)
