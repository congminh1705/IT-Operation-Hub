"""PostgreSQL storage for private assistant conversations and the pilot switch."""

from datetime import datetime, timedelta
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import DateTime, ForeignKey, String, Text, delete, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.commands import CommandResult
from app.infrastructure.models import Base
from app.modules.auth.models import Account
from app.modules.reports.tickets import ReportPeriodFilters
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.conversation import conversation_access
from app.modules.tickets.models import Ticket
from app.modules.tickets.read import TicketAccess

from .business import BusinessCard
from .report_facts import ReportFacts
from .surfaces import AssistantSurface, reply_layout

type Visibility = Literal["PUBLIC", "INTERNAL"]
type Receipt = tuple[UUID, int, int, str]
CHAT_RETENTION = timedelta(days=30)


class Conversation(Base):
    __tablename__ = "assistant_conversation"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"), index=True)
    visibility: Mapped[str] = mapped_column(String(8))
    ticket_id: Mapped[UUID | None] = mapped_column(ForeignKey("ticket.id"))
    version: Mapped[int]
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatTurn(Base):
    __tablename__ = "assistant_turn"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("assistant_conversation.id", ondelete="CASCADE"), index=True
    )
    request_key: Mapped[str] = mapped_column(String(64))
    request_hash: Mapped[str] = mapped_column(String(64))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    references: Mapped[list[list[str | int]]] = mapped_column(JSONB)
    citations: Mapped[list[str]] = mapped_column(JSONB)
    version: Mapped[int]
    settings_version: Mapped[int]
    state: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AssistantConfig(Base):
    __tablename__ = "assistant_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int]
    enabled: Mapped[bool]


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visibility: Visibility
    ticket_id: UUID | None = None


class ConversationView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: UUID
    owner_id: UUID
    visibility: Visibility
    version: int
    ticket_id: UUID | None = None


class AssistantLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["ticket", "asset"]
    id: UUID


class AssistantMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=200)
    expectedVersion: int = Field(ge=1, strict=True)
    lookup: AssistantLookup | None = None
    ticket_action: Literal["summary", "reply_draft"] | None = None
    report_filters: ReportPeriodFilters | None = None


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_reference: str
    source_version: int
    label: str


class AssistantResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: UUID
    conversation_id: UUID
    content: str
    question: str | None
    citations: list[Citation]
    outcome: Literal["ANSWER", "DRAFT", "NEEDS_INFORMATION", "REFUSED"]

    report: ReportFacts | None = None
    business: BusinessCard | None = None
    surface: AssistantSurface | None = None

    @model_validator(mode="after")
    def bind_layout(self) -> Self:
        self.surface = reply_layout(
            f"{self.conversation_id}-{self.message_id}",
            self.outcome,
            bool(self.citations),
            self.business.kind if self.business else None,
        )
        return self


class AssistantResultPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AssistantResult]
    page: int
    page_size: int
    total: int


class AssistantSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int
    enabled: bool
    provider_configured: bool
    available: bool


class AssistantAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    available: bool


class AssistantSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expectedVersion: int = Field(ge=1, strict=True)
    enabled: bool
    reason: str = Field(min_length=10, max_length=500)


def require_scope(
    db: Session, actor: Account, visibility: str, ticket_id: UUID | None
) -> None:
    if ticket_id is None:
        if visibility == "INTERNAL":
            raise TicketCommandRejected(404, "NOT_FOUND")
        return
    _, internal = conversation_access(db, actor, ticket_id)
    if visibility == "INTERNAL" and not internal:
        raise TicketCommandRejected(404, "NOT_FOUND")


def own_conversation(
    db: Session,
    actor: Account,
    identifier: UUID,
    *,
    lock: bool = False,
    allow_deleted: bool = False,
) -> Conversation:
    stmt = select(Conversation).where(
        Conversation.id == identifier,
        Conversation.owner_id == actor.id,
    )
    if not allow_deleted:
        stmt = stmt.where(Conversation.deleted_at.is_(None))
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return row


def create_conversation(
    db: Session,
    actor: Account,
    body: ConversationCreate,
) -> CommandResult:
    require_scope(db, actor, body.visibility, body.ticket_id)
    row = Conversation(
        id=uuid4(),
        owner_id=actor.id,
        visibility=body.visibility,
        ticket_id=body.ticket_id,
        version=1,
    )
    db.add(row)
    return CommandResult(row.id, 1)


def conversation_view(
    db: Session, actor: Account, identifier: UUID
) -> ConversationView:
    row = own_conversation(db, actor, identifier)
    require_scope(db, actor, row.visibility, row.ticket_id)
    return ConversationView.model_validate(row)


def delete_conversation(
    db: Session,
    actor: Account,
    identifier: UUID,
    now: datetime,
) -> CommandResult:
    row = own_conversation(db, actor, identifier, lock=True, allow_deleted=True)
    if row.deleted_at is None:
        row.deleted_at = now
        row.version += 1
    return CommandResult(row.id, row.version)


def purge(db: Session, now: datetime) -> None:
    db.execute(delete(ChatTurn).where(ChatTurn.created_at <= now - CHAT_RETENTION))
    # Retain tombstone through the pilot replay window, without retaining its body.
    chat_ids = select(Conversation.id).where(Conversation.deleted_at.is_not(None))
    db.execute(delete(ChatTurn).where(ChatTurn.conversation_id.in_(chat_ids)))
    db.execute(
        delete(Conversation).where(Conversation.deleted_at <= now - CHAT_RETENTION)
    )


class ConversationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ConversationView]
    total: int
    page: int
    page_size: int


def list_conversations(
    db: Session, actor: Account, page: int, page_size: int
) -> ConversationPage:
    access = TicketAccess.resolve(db, actor)
    public_ticket = (
        select(Ticket.id)
        .where(Ticket.id == Conversation.ticket_id, access.predicate())
        .exists()
    )
    internal_ticket = (
        select(Ticket.id)
        .where(Ticket.id == Conversation.ticket_id, access.predicate("work"))
        .exists()
    )
    query = select(Conversation).where(
        Conversation.owner_id == actor.id,
        Conversation.deleted_at.is_(None),
        or_(
            (Conversation.visibility == "PUBLIC")
            & or_(Conversation.ticket_id.is_(None), public_ticket),
            (Conversation.visibility == "INTERNAL") & internal_ticket,
        ),
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Conversation.id).offset((page - 1) * page_size).limit(page_size)
    )
    return ConversationPage(
        items=[ConversationView.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
