"""Human-confirmed actions on a task in an internal ticket conversation."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, ForeignKey, String, delete, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.models import Base
from app.modules.auth.models import Account
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.work_management.allocation import (
    TaskProgress,
    allowed_performer,
    lock_work_task,
    update_task_progress,
)
from app.modules.work_management.lifecycle import (
    EVENTS,
    TaskState,
    TaskTransition,
    assert_dependencies_done,
    transition_task,
    valid_human_result,
)
from app.modules.work_management.models import PlanVersion, WorkTask
from app.modules.work_management.service import task_query

from .storage import Conversation, own_conversation, require_scope
from .ticket_actions import TTL

type TaskAction = Literal["start", "block", "progress", "result", "done"]

TARGETS = {
    "start": TaskState.IN_PROGRESS,
    "block": TaskState.BLOCKED,
    "done": TaskState.DONE,
}


class TaskActionCard(Base):
    __tablename__ = "assistant_task_action"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("assistant_conversation.id", ondelete="SET NULL")
    )
    task_id: Mapped[UUID] = mapped_column(ForeignKey("work_task.id"))
    kind: Mapped[str] = mapped_column(String(12))
    version: Mapped[int]
    task_version: Mapped[int]
    digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    payload: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    receipt: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))


class TaskActionFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    task_version: int = Field(ge=1, strict=True)
    remaining_minutes: int | None = Field(
        default=None, ge=0, le=2_147_483_647, strict=True
    )
    result: str | None = Field(default=None, max_length=10000)
    reason: str | None = Field(default=None, max_length=10000)


class TaskActionCreate(TaskActionFields):
    conversation_id: UUID
    task_id: UUID
    kind: TaskAction


class TaskActionEdit(TaskActionFields):
    expectedVersion: int = Field(ge=1, strict=True)


class TaskActionView(TaskActionFields):
    id: UUID
    task_id: UUID
    kind: str
    version: int
    preview_digest: str
    expires_at: datetime


class TaskActionOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    task_id: UUID
    ticket_id: UUID
    kind: str
    task_version: int
    status: str
    remaining_minutes: int
    result: str | None


def own(db: Session, actor: Account, id: UUID, *, lock: bool = False) -> TaskActionCard:
    query = select(TaskActionCard).where(
        TaskActionCard.id == id, TaskActionCard.owner_id == actor.id
    )
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return row


def task_for_actor(db: Session, actor: Account, task_id: UUID) -> tuple[WorkTask, UUID]:
    if actor.role == "REQUESTER":
        raise TicketCommandRejected(403, "FORBIDDEN")
    task = db.scalar(task_query(db, actor).where(WorkTask.id == task_id))
    if task is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    allowed_performer(actor, task)
    plan = db.get(PlanVersion, task.plan_version_id)
    assert plan is not None
    return task, plan.ticket_id


def validate_scope(db: Session, actor: Account, row: TaskActionCard) -> None:
    if row.conversation_id is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    chat = own_conversation(db, actor, row.conversation_id, lock=True)
    _, ticket_id = task_for_actor(db, actor, row.task_id)
    if chat.visibility != "INTERNAL" or chat.ticket_id != ticket_id:
        raise TicketCommandRejected(404, "NOT_FOUND")
    require_scope(db, actor, chat.visibility, ticket_id)


def command_for(
    db: Session, actor: Account, row: TaskActionCard, body: TaskActionFields
) -> TaskProgress | TaskTransition:
    validate_scope(db, actor, row)
    task, plan = lock_work_task(db, actor, row.task_id, body.task_version)
    allowed_performer(actor, task)
    if plan.state != "Effective":
        raise TicketCommandRejected(409, "PLAN_NOT_EFFECTIVE")
    if body.result is not None and not valid_human_result(body.result):
        raise TicketCommandRejected(422, "INVALID_RESULT")
    if body.reason is not None and (not body.reason or chr(0) in body.reason):
        raise TicketCommandRejected(422, "INVALID_REASON")
    if row.kind in ("progress", "result"):
        if task.status not in ("In Progress", "Blocked") or task.assignee_id is None:
            raise TicketCommandRejected(409, "TASK_PROGRESS_UNAVAILABLE")
        if (
            body.reason is not None
            or (row.kind == "progress" and body.remaining_minutes is None)
            or (row.kind == "result" and body.result is None)
        ):
            raise TicketCommandRejected(422, "INVALID_INPUT")
        remaining = body.remaining_minutes
        if remaining is None:
            remaining = task.remaining_minutes
        if remaining > task.remaining_minutes:
            raise TicketCommandRejected(409, "ALLOCATION_REQUIRED")
        return TaskProgress(
            expectedVersion=body.task_version,
            remaining_minutes=remaining,
            result=body.result,
        )
    target = TARGETS.get(row.kind)
    if target is None:
        raise TicketCommandRejected(422, "UNSUPPORTED_TASK_ACTION")
    if row.kind == "start":
        assert_dependencies_done(db, task)
    if (TaskState(task.status), target) not in EVENTS:
        raise TicketCommandRejected(409, "INVALID_TASK_TRANSITION")
    if row.kind == "done":
        if body.remaining_minutes != 0 or not valid_human_result(body.result):
            raise TicketCommandRejected(422, "INCOMPLETE_TASK_RESULT")
    elif body.remaining_minutes is not None or body.result is not None:
        raise TicketCommandRejected(422, "UNEXPECTED_PROGRESS")
    if row.kind == "block" and not body.reason:
        raise TicketCommandRejected(422, "REASON_REQUIRED")
    if row.kind != "block" and body.reason is not None:
        raise TicketCommandRejected(422, "INVALID_INPUT")
    return TaskTransition(
        expectedVersion=body.task_version,
        target_status=target,
        remaining_minutes=body.remaining_minutes,
        result=body.result,
        reason=body.reason,
    )


def digest(row: TaskActionCard) -> str:
    fields = [
        str(row.id),
        str(row.owner_id),
        str(row.conversation_id),
        str(row.task_id),
        row.kind,
        row.version,
        row.task_version,
        row.expires_at.astimezone(UTC).isoformat(),
        row.payload,
    ]
    return sha256(
        json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def fill(
    db: Session,
    actor: Account,
    row: TaskActionCard,
    body: TaskActionFields,
    now: datetime,
) -> CommandResult:
    command_for(db, actor, row, body)
    row.task_version = body.task_version
    row.payload = body.model_dump(include={"remaining_minutes", "result", "reason"})
    row.expires_at = now + TTL
    row.digest = digest(row)
    return CommandResult(row.id, row.version)


def prepare(
    db: Session, actor: Account, body: TaskActionCreate, now: datetime
) -> CommandResult:
    row = TaskActionCard(
        id=uuid4(),
        owner_id=actor.id,
        conversation_id=body.conversation_id,
        task_id=body.task_id,
        kind=body.kind,
        version=1,
    )
    result = fill(db, actor, row, body, now)
    db.add(row)
    return result


def edit(
    db: Session, actor: Account, id: UUID, body: TaskActionEdit, now: datetime
) -> CommandResult:
    row = own(db, actor, id, lock=True)
    if row.receipt is not None or row.version != body.expectedVersion:
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    row.version += 1
    return fill(db, actor, row, body, now)


def preview(
    db: Session, actor: Account, result: CommandResult, now: datetime
) -> TaskActionView:
    row = own(db, actor, result.id)
    if row.payload is None or row.version != result.version or row.expires_at <= now:
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    fields = TaskActionFields.model_validate(
        {"task_version": row.task_version, **row.payload}
    )
    command_for(db, actor, row, fields)
    return TaskActionView(
        **fields.model_dump(),
        id=row.id,
        task_id=row.task_id,
        kind=row.kind,
        version=row.version,
        preview_digest=row.digest,
        expires_at=row.expires_at,
    )


def confirm(
    db: Session,
    actor: Account,
    id: UUID,
    version: int,
    preview_digest: str,
    clock: Clock,
) -> CommandResult:
    row = own(db, actor, id, lock=True)
    if row.version != version or row.digest != preview_digest:
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    if row.receipt is None:
        if (
            row.payload is None
            or row.expires_at <= read_utc(clock)
            or row.digest != digest(row)
        ):
            raise TicketCommandRejected(409, "STALE_PREVIEW")
        fields = TaskActionFields.model_validate(
            {"task_version": row.task_version, **row.payload}
        )
        payload = command_for(db, actor, row, fields)
        if isinstance(payload, TaskProgress):
            native = update_task_progress(db, actor, row.task_id, payload, clock)
        else:
            native = transition_task(db, actor, row.task_id, payload, clock)
        db.flush()
        task, ticket_id = task_for_actor(db, actor, native.id)
        row.receipt = TaskActionOutcome(
            id=row.id,
            task_id=native.id,
            ticket_id=ticket_id,
            kind=row.kind,
            task_version=native.version,
            status=task.status,
            remaining_minutes=task.remaining_minutes,
            result=task.result,
        ).model_dump(mode="json")
        row.payload = None
    return CommandResult(row.id, row.version)


def outcome(db: Session, actor: Account, id: UUID) -> TaskActionOutcome:
    row = own(db, actor, id)
    if row.receipt is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    _, ticket_id = task_for_actor(db, actor, row.task_id)
    require_scope(db, actor, "INTERNAL", ticket_id)
    return TaskActionOutcome.model_validate(row.receipt)


def purge_expired_task_actions(db: Session, now: datetime) -> None:
    closed = select(Conversation.id).where(Conversation.deleted_at.is_not(None))
    db.execute(
        delete(TaskActionCard).where(
            TaskActionCard.receipt.is_(None),
            or_(
                TaskActionCard.expires_at <= now,
                TaskActionCard.conversation_id.is_(None),
                TaskActionCard.conversation_id.in_(closed),
            ),
        )
    )
