"""Durable, redacted terminal assignment refusals for operational reporting."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, String
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database import Database
from app.infrastructure.models import Base


class AssignmentRefusal(Base):
    __tablename__ = "automation_assignment_refusal"

    intent_id: Mapped[UUID] = mapped_column(primary_key=True)
    source_event_id: Mapped[UUID]
    task_id: Mapped[UUID]
    team_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(String(16))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


def remember_assignment_refusal(
    database: Database,
    intent_id: UUID,
    source_event_id: UUID,
    task_id: UUID,
    team_id: UUID,
    status: str,
    recorded_at: datetime,
) -> None:
    if status not in {"conflict", "denied", "failed", "stale", "infeasible"}:
        return
    with database.transaction() as db:
        db.execute(
            insert(AssignmentRefusal)
            .values(
                intent_id=intent_id,
                source_event_id=source_event_id,
                task_id=task_id,
                team_id=team_id,
                status=status,
                recorded_at=recorded_at,
            )
            .on_conflict_do_nothing(index_elements=["intent_id"])
        )
