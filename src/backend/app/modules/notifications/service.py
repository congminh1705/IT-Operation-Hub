"""Durable inbox effects; never persist comment text or trust delivery-time ACLs."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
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
from app.infrastructure.database import Database
from app.infrastructure.models import Base, DomainEvent, Scalar
from app.modules.auth.models import Account
from app.modules.sla.scanner import SLAIntent
from app.modules.tickets.lifecycle import TRANSITION_EVENTS
from app.modules.tickets.models import Ticket, TicketComment
from app.modules.tickets.read import TicketAccess
from app.modules.work_management.models import WorkTask
from app.modules.work_management.service import task_query

PURPOSES = (
    "ticket.created_notification",
    "ticket.assignment_notification",
    "ticket.comment_notification",
    "ticket.state_notification",
    "task.assignment_notification",
)
ASSIGNMENTS = {
    "task.assigned",
    "task.assignment_overridden",
    "task.assignment_automated",
    "task.assignment_compensated",
}


class Notification(Base):
    __tablename__ = "notification"
    __table_args__ = (
        UniqueConstraint(
            "source_key", "recipient_id", name="uq_notification_source_recipient"
        ),
        Index("ix_notification_inbox", "recipient_id", "created_at", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(200))
    recipient_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))
    kind: Mapped[str] = mapped_column(String(30))
    target_type: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def visible(
    db: Session, actor: Account, target_type: str, target_id: UUID, kind: str
) -> bool:
    if not actor.active:
        return False
    if target_type == "task":
        if actor.role not in ("TECHNICIAN", "IT_MANAGER", "ADMIN"):
            return False
        return (
            db.scalar(task_query(db, actor).where(WorkTask.id == target_id)) is not None
        )
    access = TicketAccess.resolve(db, actor)
    ticket = db.scalar(select(Ticket).where(Ticket.id == target_id, access.predicate()))
    return ticket is not None and (
        kind not in ("internal_note", "sla") or access.can_view_internal(ticket)
    )


def persist(
    db: Session,
    source: str,
    recipient: UUID,
    kind: str,
    target_type: str,
    target_id: UUID,
    at: datetime,
) -> int:
    actor = db.get(Account, recipient, populate_existing=True)
    if actor is None or not visible(db, actor, target_type, target_id, kind):
        return 0
    identifier = db.execute(
        insert(Notification)
        .values(
            id=uuid4(),
            source_key=source,
            recipient_id=recipient,
            kind=kind,
            target_type=target_type,
            target_id=target_id,
            created_at=at,
        )
        .on_conflict_do_nothing()
        .returning(Notification.id)
    ).scalar_one_or_none()
    return int(identifier is not None)


def consume_notification(db: Session, event: DomainEvent) -> dict[str, Scalar]:
    # BR-12: the requester created the ticket. A later assignment has its
    # own event and must not turn delayed creation into another notification.
    if event.event_type == "ticket.created":
        return {"created": 0}
    candidates: set[UUID] = set()
    target_id, target_type = event.aggregate_id, "ticket"
    kind = "state"
    if event.aggregate_type == "work_task" and event.event_type in ASSIGNMENTS:
        task = db.get(WorkTask, event.aggregate_id, populate_existing=True)
        if (
            task is None
            or task.assignee_id is None
            or str(task.assignee_id) != event.payload.get("assignee_id")
        ):
            return {"created": 0}
        target_type, kind = "task", "assignment"
        candidates.add(task.assignee_id)
    else:
        comment = (
            db.get(TicketComment, event.aggregate_id)
            if event.aggregate_type == "ticket_comment"
            else None
        )
        if comment is not None and event.event_type == "ticket.comment_added":
            target_id = comment.ticket_id
            kind = "internal_note" if comment.visibility == "INTERNAL" else "comment"
        elif event.aggregate_type != "ticket" or event.event_type not in {
            *TRANSITION_EVENTS.values(),
            "ticket.assigned",
        }:
            return {"created": 0}
        ticket = db.get(Ticket, target_id, populate_existing=True)
        if ticket is None:
            return {"created": 0}
        if event.event_type == "ticket.assigned":
            kind = "assignment"
            if str(ticket.assignee_id) != event.payload.get("assignee_id"):
                return {"created": 0}
        if kind in ("state", "comment"):
            candidates.add(ticket.requester_id)
        if ticket.assignee_id is not None:
            candidates.add(ticket.assignee_id)
    # Automated assignment is performed by the policy, not its human grantor.
    if event.event_type != "task.assignment_automated":
        candidates.discard(event.actor_id)
    created = sum(
        persist(
            db,
            str(event.id),
            recipient,
            kind,
            target_type,
            target_id,
            event.occurred_at,
        )
        for recipient in sorted(candidates)
    )
    return {"created": created}


def deliver_sla(database: Database, clock: Clock) -> None:
    with database.transaction() as db:
        intents = db.scalars(
            select(SLAIntent)
            .where(SLAIntent.processed_at.is_(None))
            .order_by(SLAIntent.detected_at, SLAIntent.ticket_id)
            .limit(500)
            .with_for_update(skip_locked=True)
        )
        for intent in intents:
            ticket = db.get(Ticket, intent.ticket_id, populate_existing=True)
            if (
                ticket is None
                or ticket.adjustment_revision != intent.adjustment_revision
            ):
                intent.processed_at = read_utc(clock)
                continue
            actor = db.get(Account, intent.recipient_id, populate_existing=True)
            managers = db.scalar(
                select(Account.id)
                .where(Account.active.is_(True), Account.role == "IT_MANAGER")
                .limit(1)
            )
            eligible = actor is not None and (
                actor.role == "IT_MANAGER"
                or (actor.role == "ADMIN" and managers is None)
                or ticket.assignee_id == actor.id
            )
            if eligible:
                source = f"sla:{intent.ticket_id}:{intent.adjustment_revision}:{intent.clock_type}:{intent.threshold}"
                persist(
                    db,
                    source,
                    intent.recipient_id,
                    "sla",
                    "ticket",
                    intent.ticket_id,
                    intent.detected_at,
                )
            intent.processed_at = read_utc(clock)
