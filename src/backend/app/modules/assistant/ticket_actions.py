"""Trusted preview registry for native ticket actions."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import DateTime, ForeignKey, String, delete, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import AuditReason
from app.infrastructure.models import Base
from app.modules.auth.models import Account
from app.modules.tickets.assignment import TicketCommandRejected, check_version
from app.modules.tickets.conversation import (
    CommentCreate,
    conversation_access,
    create_comment,
    validate_comment,
)
from app.modules.tickets.lifecycle import (
    TicketTransition,
    transition_ticket,
    validate_transition,
)
from app.modules.tickets.service import TicketStatus

from .storage import (
    CHAT_RETENTION,
    ChatTurn,
    Conversation,
    own_conversation,
    require_scope,
)
from .ticket_assistance import validated_snapshot

type Action = Literal["reply", "note", "wait", "resolve", "accept", "reopen", "cancel"]
TTL = timedelta(minutes=15)
REGISTRY_REVISION = 1


@dataclass(frozen=True)
class Rule:
    audience: Literal["PUBLIC", "INTERNAL"]
    transition: TicketStatus | None
    public_message: bool = False
    source_states: frozenset[TicketStatus] | None = None


REGISTRY: dict[Action, Rule] = {
    "reply": Rule("PUBLIC", None),
    "note": Rule("INTERNAL", None),
    "wait": Rule("PUBLIC", TicketStatus.PENDING, True),
    "resolve": Rule("PUBLIC", TicketStatus.RESOLVED, True),
    "accept": Rule("PUBLIC", TicketStatus.CLOSED),
    "reopen": Rule(
        "PUBLIC",
        TicketStatus.IN_PROGRESS,
        source_states=frozenset({TicketStatus.RESOLVED, TicketStatus.CLOSED}),
    ),
    "cancel": Rule("PUBLIC", TicketStatus.CANCELLED),
}


class TicketActionPreview(Base):
    __tablename__ = "assistant_ticket_action"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"), index=True)
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("assistant_conversation.id", ondelete="SET NULL")
    )
    ticket_id: Mapped[UUID] = mapped_column(ForeignKey("ticket.id"))
    kind: Mapped[str] = mapped_column(String(12))
    audience: Mapped[str] = mapped_column(String(8))
    version: Mapped[int]
    ticket_version: Mapped[int]
    digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    payload: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    draft_turn_id: Mapped[UUID | None]
    result_id: Mapped[UUID | None]


class ActionFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ticket_version: int = Field(ge=1, strict=True)
    text: str | None = Field(default=None, max_length=10000)
    reason: str | None = Field(default=None, max_length=10000)
    reason_code: AuditReason | None = None


class ActionCreate(ActionFields):
    conversation_id: UUID
    kind: Action
    draft_turn_id: UUID | None = None


class ActionEdit(ActionFields):
    expectedVersion: int = Field(ge=1, strict=True)


class ActionConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expectedVersion: int = Field(ge=1, strict=True)
    preview_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def strict_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Explicit confirmation required")
        return value


class ActionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    kind: str
    ticket_id: UUID
    audience: str
    version: int
    ticket_version: int
    preview_digest: str
    expires_at: datetime
    text: str | None
    reason: str | None
    reason_code: AuditReason | None


class ActionOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    ticket_id: UUID
    kind: str
    effect_id: UUID
    current_status: str
    ticket_version: int


def rule_for(kind: str) -> Rule:
    for name, rule in REGISTRY.items():
        if name == kind:
            return rule
    raise TicketCommandRejected(422, "UNSUPPORTED_TICKET_ACTION")


def scope(
    db: Session, actor: Account, chat_id: UUID | None, rule: Rule
) -> Conversation:
    if chat_id is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    chat = own_conversation(db, actor, chat_id, lock=True)
    if chat.ticket_id is None or chat.visibility != rule.audience:
        raise TicketCommandRejected(404, "NOT_FOUND")
    require_scope(db, actor, chat.visibility, chat.ticket_id)
    return chat


def native_payload(rule: Rule, body: ActionFields) -> CommentCreate | TicketTransition:
    try:
        if rule.transition is None:
            if body.reason is not None or body.reason_code is not None:
                raise TicketCommandRejected(422, "INVALID_INPUT")
            return CommentCreate(content=body.text or "", visibility=rule.audience)
        if body.text is not None and not rule.public_message:
            raise TicketCommandRejected(422, "INVALID_INPUT")
        return TicketTransition(
            expectedVersion=body.ticket_version,
            target_status=rule.transition,
            reason=body.reason,
            reason_code=body.reason_code,
            public_message=body.text,
        )
    except ValidationError:
        raise TicketCommandRejected(422, "INVALID_INPUT") from None


def validate_draft(
    db: Session,
    actor: Account,
    chat: Conversation,
    rule: Rule,
    turn_id: UUID | None,
    now: datetime,
) -> None:
    if turn_id is None:
        return
    turn = db.get(ChatTurn, turn_id)
    if (
        rule.transition is not None
        or turn is None
        or turn.conversation_id != chat.id
        or turn.state != "ticket_draft"
        or turn.created_at <= now - CHAT_RETENTION
        or validated_snapshot(db, actor, chat, turn) is None
    ):
        raise TicketCommandRejected(404, "NOT_FOUND")


def validate_native(
    db: Session,
    actor: Account,
    ticket_id: UUID,
    ticket_version: int,
    payload: CommentCreate | TicketTransition,
    rule: Rule,
) -> None:
    if isinstance(payload, CommentCreate):
        ticket, _ = validate_comment(db, actor, ticket_id, payload)
        check_version(ticket, ticket_version)
    else:
        _, source, _, _ = validate_transition(db, actor, ticket_id, payload)
        if rule.source_states is not None and source not in rule.source_states:
            raise TicketCommandRejected(409, "INVALID_TRANSITION")


def digest(row: TicketActionPreview) -> str:
    canonical = json.dumps(
        [
            REGISTRY_REVISION,
            str(row.owner_id),
            str(row.id),
            str(row.conversation_id),
            str(row.ticket_id),
            row.kind,
            row.audience,
            row.version,
            row.ticket_version,
            row.expires_at.astimezone(UTC).isoformat(),
            row.payload,
            str(row.draft_turn_id),
        ],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return sha256(canonical.encode()).hexdigest()


def own(
    db: Session, actor: Account, id: UUID, *, lock: bool = False
) -> TicketActionPreview:
    statement = select(TicketActionPreview).where(
        TicketActionPreview.id == id, TicketActionPreview.owner_id == actor.id
    )
    row = db.scalar(statement.with_for_update() if lock else statement)
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return row


def fill(
    db: Session,
    actor: Account,
    row: TicketActionPreview,
    chat: Conversation,
    rule: Rule,
    body: ActionFields,
    now: datetime,
) -> CommandResult:
    validate_draft(db, actor, chat, rule, row.draft_turn_id, now)
    validate_native(
        db, actor, row.ticket_id, body.ticket_version, native_payload(rule, body), rule
    )
    row.ticket_version = body.ticket_version
    row.payload = body.model_dump(
        mode="json", include={"text", "reason", "reason_code"}
    )
    row.expires_at = now + TTL
    row.digest = digest(row)
    return CommandResult(row.id, row.version)


def prepare(
    db: Session, actor: Account, body: ActionCreate, now: datetime
) -> CommandResult:
    rule = rule_for(body.kind)
    chat = scope(db, actor, body.conversation_id, rule)
    assert chat.ticket_id is not None
    row = TicketActionPreview(
        id=uuid4(),
        owner_id=actor.id,
        conversation_id=chat.id,
        ticket_id=chat.ticket_id,
        kind=body.kind,
        audience=rule.audience,
        version=1,
        draft_turn_id=body.draft_turn_id,
    )
    result = fill(db, actor, row, chat, rule, body, now)
    db.add(row)
    return result


def edit(
    db: Session, actor: Account, id: UUID, body: ActionEdit, now: datetime
) -> CommandResult:
    row = own(db, actor, id, lock=True)
    rule = rule_for(row.kind)
    chat = scope(db, actor, row.conversation_id, rule)
    if row.result_id is not None or row.version != body.expectedVersion:
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    row.version += 1
    return fill(db, actor, row, chat, rule, body, now)


def preview(
    db: Session, actor: Account, result: CommandResult, now: datetime
) -> ActionView:
    row = own(db, actor, result.id)
    rule = rule_for(row.kind)
    chat = scope(db, actor, row.conversation_id, rule)
    if row.payload is None or row.version != result.version or row.expires_at <= now:
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    body = ActionFields.model_validate(
        {"ticket_version": row.ticket_version, **row.payload}
    )
    validate_draft(db, actor, chat, rule, row.draft_turn_id, now)
    validate_native(
        db, actor, row.ticket_id, row.ticket_version, native_payload(rule, body), rule
    )
    return ActionView(
        id=row.id,
        kind=row.kind,
        ticket_id=row.ticket_id,
        audience=row.audience,
        version=row.version,
        ticket_version=row.ticket_version,
        preview_digest=row.digest,
        expires_at=row.expires_at,
        text=body.text,
        reason=body.reason,
        reason_code=body.reason_code,
    )


def confirm(
    db: Session, actor: Account, id: UUID, body: ActionConfirm, clock: Clock
) -> CommandResult:
    row = own(db, actor, id, lock=True)
    if row.version != body.expectedVersion or row.digest != body.preview_digest:
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    if row.result_id is None:
        now = read_utc(clock)
        rule = rule_for(row.kind)
        chat = scope(db, actor, row.conversation_id, rule)
        if row.payload is None or row.expires_at <= now or row.digest != digest(row):
            raise TicketCommandRejected(409, "STALE_PREVIEW")
        validate_draft(db, actor, chat, rule, row.draft_turn_id, now)
        payload = native_payload(
            rule,
            ActionFields.model_validate(
                {"ticket_version": row.ticket_version, **row.payload}
            ),
        )
        validate_native(db, actor, row.ticket_id, row.ticket_version, payload, rule)
        if isinstance(payload, CommentCreate):
            result = create_comment(db, actor, row.ticket_id, payload, clock)
        else:
            result = transition_ticket(db, actor, row.ticket_id, payload, clock)
        row.result_id = result.id
        row.payload = None
        row.draft_turn_id = None
    return CommandResult(row.id, row.version)


def outcome(db: Session, actor: Account, id: UUID) -> ActionOutcome:
    row = own(db, actor, id)
    if row.result_id is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    ticket, internal = conversation_access(db, actor, row.ticket_id)
    if row.audience == "INTERNAL" and not internal:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return ActionOutcome(
        id=id,
        ticket_id=ticket.id,
        kind=row.kind,
        effect_id=row.result_id,
        current_status=ticket.status,
        ticket_version=ticket.version,
    )


def purge_expired_actions(db: Session, now: datetime) -> None:
    closed = select(Conversation.id).where(Conversation.deleted_at.is_not(None))
    db.execute(
        delete(TicketActionPreview).where(
            TicketActionPreview.result_id.is_(None),
            or_(
                TicketActionPreview.expires_at <= now,
                TicketActionPreview.conversation_id.is_(None),
                TicketActionPreview.conversation_id.in_(closed),
            ),
        )
    )
