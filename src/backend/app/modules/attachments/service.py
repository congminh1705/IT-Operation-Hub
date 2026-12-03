"""Journal private objects before storage writes and bind them atomically."""

from datetime import datetime, timedelta
from logging import getLogger
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, ForeignKey, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.commands import CommandResult
from app.infrastructure.database import Database
from app.infrastructure.models import Base
from app.modules.auth.models import Account
from app.modules.tickets.assignment import (
    TicketCommandRejected,
    lock_ticket,
    require_ticket_not_held,
)
from app.modules.tickets.conversation import conversation_access
from app.modules.tickets.models import TicketComment

from .storage import PrivateStorage


class Attachment(Base):
    __tablename__ = "ticket_attachment"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    batch_id: Mapped[UUID] = mapped_column(index=True)
    ticket_id: Mapped[UUID | None] = mapped_column(ForeignKey("ticket.id"), index=True)
    comment_id: Mapped[UUID | None] = mapped_column(ForeignKey("ticket_comment.id"))
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(32))
    size_bytes: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AttachmentView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    ticket_id: UUID
    comment_id: UUID | None
    filename: str
    size_bytes: int
    visibility: str


class AttachmentBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AttachmentView]


def reserve(
    database: Database, files: list[tuple[str, str, bytes]], now: datetime
) -> tuple[UUID, dict[UUID, bytes]]:
    batch = uuid4()
    objects: dict[UUID, bytes] = {}
    with database.transaction() as db:
        for name, media, content in files:
            key = uuid4()
            objects[key] = content
            db.add(
                Attachment(
                    id=key,
                    batch_id=batch,
                    filename=name,
                    media_type=media,
                    size_bytes=len(content),
                    created_at=now,
                )
            )
    return batch, objects


def audience(
    db: Session, actor: Account, ticket_id: UUID, comment_id: UUID | None
) -> str:
    _, internal = conversation_access(db, actor, ticket_id)
    if comment_id is None:
        return "PUBLIC"
    comment = db.get(TicketComment, comment_id)
    if (
        comment is None
        or comment.ticket_id != ticket_id
        or (comment.visibility == "INTERNAL" and not internal)
    ):
        raise TicketCommandRejected(404, "NOT_FOUND")
    return comment.visibility


def view(db: Session, actor: Account, row: Attachment) -> AttachmentView:
    if row.ticket_id is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return AttachmentView(
        id=row.id,
        ticket_id=row.ticket_id,
        comment_id=row.comment_id,
        filename=row.filename,
        size_bytes=row.size_bytes,
        visibility=audience(db, actor, row.ticket_id, row.comment_id),
    )


def bind(
    db: Session,
    actor: Account,
    storage: PrivateStorage,
    batch: UUID,
    ticket_id: UUID,
    comment_id: UUID | None,
    files: dict[UUID, bytes],
) -> CommandResult:
    ticket = lock_ticket(db, ticket_id)
    audience(db, actor, ticket_id, comment_id)
    require_ticket_not_held(db, ticket_id)
    if ticket.status in ("Closed", "Cancelled"):
        raise TicketCommandRejected(409, "TICKET_READ_ONLY")
    if (
        comment_id is not None
        and db.get_one(TicketComment, comment_id).author_id != actor.id
    ):
        raise TicketCommandRejected(403, "FORBIDDEN")
    rows = list(
        db.scalars(
            select(Attachment)
            .where(Attachment.batch_id == batch, Attachment.ticket_id.is_(None))
            .order_by(Attachment.id)
            .with_for_update()
        )
    )
    if {row.id for row in rows} != files.keys():
        raise TicketCommandRejected(503, "UNAVAILABLE")
    for row in rows:
        try:
            storage.put(row.id, files[row.id], row.media_type)
        except Exception as exc:
            raise TicketCommandRejected(503, "UNAVAILABLE") from exc
        row.ticket_id = ticket_id
        row.comment_id = comment_id
    return CommandResult(batch, 1)


def reconcile(
    database: Database,
    storage: PrivateStorage,
    now: datetime,
    *,
    batch: UUID | None = None,
) -> None:
    with database.transaction() as db:
        query = select(Attachment).where(Attachment.ticket_id.is_(None))
        if batch is None:
            query = query.where(Attachment.created_at < now - timedelta(hours=1))
        else:
            query = query.where(Attachment.batch_id == batch)
        rows = db.scalars(
            query.order_by(Attachment.created_at, Attachment.id)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        for row in rows:
            try:
                storage.delete(row.id)
            except Exception:  # noqa: BLE001 - retry private store failures on the next sweep
                getLogger(__name__).warning(
                    "Private attachment cleanup failed for %s", row.id
                )
                continue
            db.delete(row)
