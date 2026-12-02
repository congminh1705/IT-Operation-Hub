from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.database import Database
from app.infrastructure.models import Base
from app.modules.auth.models import Account
from app.modules.sla.projection import project_sla
from app.modules.tickets.models import Ticket, TicketSLABreach


class SLAIntent(Base):
    __tablename__ = "sla_notification_intent"

    ticket_id: Mapped[UUID] = mapped_column(ForeignKey("ticket.id"), primary_key=True)
    adjustment_revision: Mapped[int] = mapped_column(primary_key=True)
    clock_type: Mapped[str] = mapped_column(String(10), primary_key=True)
    threshold: Mapped[int] = mapped_column(primary_key=True)
    recipient_id: Mapped[UUID] = mapped_column(
        ForeignKey("auth_account.id"), primary_key=True
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    crossed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SLAScanState(Base):
    __tablename__ = "sla_scan_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    last_completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


SCAN_INTERVAL = 60


def scan_ticket(
    db: Session, ticket: Ticket, now: datetime, management: list[Account]
) -> None:
    projection = project_sla(ticket, now)
    recipients = {row.id for row in management}
    if ticket.assignee_id is not None:
        assignee = db.get(Account, ticket.assignee_id, populate_existing=True)
        if assignee is not None and assignee.active:
            recipients.add(assignee.id)
    for name, view in (
        ("response", projection.response),
        ("resolution", projection.resolution),
    ):
        if view.label not in ("at_risk", "breached") or view.threshold is None:
            continue
        threshold = view.threshold
        used_at_crossing = (view.budget_seconds * threshold + 99) // 100
        crossing = None
        if ticket.adjustment_revision == 0:
            if name == "response":
                crossing = ticket.created_at + timedelta(seconds=used_at_crossing)
            elif ticket.resolution_used_seconds < used_at_crossing:
                crossing = ticket.resolution_started_at + timedelta(
                    seconds=used_at_crossing - ticket.resolution_used_seconds
                )
        scope = {
            "ticket_id": ticket.id,
            "adjustment_revision": ticket.adjustment_revision,
            "clock_type": name,
        }
        if threshold == 100:
            db.execute(
                insert(TicketSLABreach)
                .values(
                    **scope,
                    priority=ticket.priority,
                    elapsed_seconds=view.elapsed_seconds,
                    budget_seconds=view.budget_seconds,
                    detected_at=now,
                    crossed_at=crossing,
                )
                .on_conflict_do_nothing()
            )
        if recipients:
            db.execute(
                insert(SLAIntent)
                .values(
                    [
                        {
                            **scope,
                            "threshold": threshold,
                            "recipient_id": recipient,
                            "detected_at": now,
                            "crossed_at": crossing,
                        }
                        for recipient in sorted(recipients)
                    ]
                )
                .on_conflict_do_nothing()
            )


def scan_sla(database: Database, clock: Clock) -> None:
    with database.transaction() as db:
        # Serialize sweeps and leave the completion timestamp untouched on rollback.
        db.execute(
            insert(SLAScanState)
            .values(id=1, last_completed_at=read_utc(clock))
            .on_conflict_do_nothing()
        )
        state = db.get_one(SLAScanState, 1, with_for_update=True)
        now = read_utc(clock)
        candidates = list(
            db.scalars(
                select(Account).where(
                    Account.active.is_(True), Account.role.in_(("IT_MANAGER", "ADMIN"))
                )
            )
        )
        management = [
            row for row in candidates if row.role == "IT_MANAGER"
        ] or candidates
        tickets = db.scalars(
            select(Ticket)
            .where(Ticket.status.not_in(("Resolved", "Closed", "Cancelled")))
            .order_by(Ticket.id)
            .with_for_update()
        )
        for ticket in tickets:
            scan_ticket(db, ticket, now, management)
        state.last_completed_at = now


def scan_freshness(
    database: Database, now: datetime
) -> dict[str, bool | int | str | None]:
    with database.session() as db:
        state = db.get(SLAScanState, 1)
        last = state.last_completed_at if state else None
    delay = max(0, int((now - last).total_seconds())) if last else None
    return {
        "sla_last_completed_at": last.isoformat() if last else None,
        "sla_scan_age_seconds": delay,
        "sla_scan_delayed": delay is None or delay > SCAN_INTERVAL,
    }
