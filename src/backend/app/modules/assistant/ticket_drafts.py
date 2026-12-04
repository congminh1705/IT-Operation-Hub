"""Exact, owner-bound ticket preview and native confirmation."""

import json
from base64 import b64decode
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, ForeignKey, String, delete, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import Actor
from app.infrastructure.models import Base
from app.modules.assets.catalog import lock_ticket_asset
from app.modules.assets.inventory import InventoryAsset
from app.modules.attachments.service import bind
from app.modules.attachments.storage import (
    MAX_BYTES,
    MAX_FILES,
    PrivateStorage,
    Upload,
    validate,
)
from app.modules.auth.models import Account
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.intake import TicketCreate, derive_intake
from app.modules.tickets.models import Ticket
from app.modules.tickets.service import TicketPublic, create_text_ticket, public_ticket

from .storage import Conversation, own_conversation

TTL = timedelta(minutes=15)
MAX_BODY_BYTES = 65536 + MAX_FILES * (4 * ((MAX_BYTES + 2) // 3) + 4096)
REGISTRY_REVISION = 1
type Files = list[tuple[str, str, bytes]]
type Manifest = list[list[str | int]]


class TicketDraft(Base):
    __tablename__ = "assistant_ticket_draft"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("assistant_conversation.id", ondelete="SET NULL")
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"), index=True)
    version: Mapped[int]
    digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    payload: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    files: Mapped[Manifest] = mapped_column(JSONB)
    intake: Mapped[dict[str, str | int | None]] = mapped_column(JSONB)
    ticket_id: Mapped[UUID | None] = mapped_column(ForeignKey("ticket.id"), unique=True)


class FileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(max_length=255)
    media_type: str = Field(max_length=32)
    content_base64: str = Field(max_length=4 * ((MAX_BYTES + 2) // 3))


class DraftFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: TicketCreate
    files: list[FileInput] = Field(default_factory=list, max_length=MAX_FILES)


class DraftCreate(DraftFields):
    conversation_id: UUID


class DraftEdit(DraftFields):
    expectedVersion: int = Field(ge=1, strict=True)


class DraftConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expectedVersion: int = Field(ge=1, strict=True)
    preview_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]
    files: list[FileInput] = Field(default_factory=list, max_length=MAX_FILES)

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicitly_confirmed(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Explicit confirmation required")
        return value


class FilePreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str
    media_type: str
    size_bytes: int
    sha256: str


class DraftView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    version: int
    preview_digest: str
    expires_at: datetime
    ticket: TicketCreate
    priority: str
    team_id: UUID
    files: list[FilePreview]


def validated_files(items: list[FileInput]) -> Files:
    return [
        (
            item.filename,
            item.media_type.casefold(),
            validate(
                Upload(
                    item.filename,
                    item.media_type,
                    BytesIO(b64decode(item.content_base64, validate=True)),
                )
            ),
        )
        for item in items
    ]


def file_manifest(files: Files) -> Manifest:
    return [
        [name, media, len(data), sha256(data).hexdigest()]
        for name, media, data in files
    ]


def intake_snapshot(
    db: Session, actor: Account, body: TicketCreate
) -> dict[str, str | int | None]:
    facts = derive_intake(db, actor.id, body)
    asset_version = None
    if body.asset_id is not None:
        lock_ticket_asset(db, actor.id, body.asset_id)
        asset_version = db.get_one(InventoryAsset, body.asset_id).version
    return {
        "priority": facts.priority,
        "team_id": str(facts.team_id),
        "sla_policy_version": facts.sla_policy.version,
        "asset_version": asset_version,
    }


def draft_scope(db: Session, actor: Account, chat_id: UUID | None) -> None:
    if chat_id is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    chat = own_conversation(db, actor, chat_id, lock=True)
    if chat.visibility != "PUBLIC" or chat.ticket_id is not None:
        raise TicketCommandRejected(404, "NOT_FOUND")


def own_draft(
    db: Session, actor: Account, identifier: UUID, *, lock: bool = False
) -> TicketDraft:
    query = select(TicketDraft).where(
        TicketDraft.id == identifier, TicketDraft.owner_id == actor.id
    )
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return row


def digest(row: TicketDraft) -> str:
    serial = json.dumps(
        [
            REGISTRY_REVISION,
            str(row.id),
            str(row.owner_id),
            str(row.conversation_id),
            row.version,
            row.expires_at.astimezone(UTC).isoformat(),
            row.payload,
            row.files,
            row.intake,
        ],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return sha256(serial.encode()).hexdigest()


def fill(
    db: Session,
    actor: Account,
    row: TicketDraft,
    body: DraftFields,
    manifest: Manifest,
    now: datetime,
) -> None:
    row.payload = body.ticket.model_dump(mode="json", exclude_none=True)
    row.files = manifest
    row.intake = intake_snapshot(db, actor, body.ticket)
    row.expires_at = now + TTL
    row.digest = digest(row)


def prepare(
    db: Session, actor: Account, body: DraftCreate, manifest: Manifest, now: datetime
) -> CommandResult:
    draft_scope(db, actor, body.conversation_id)
    row = TicketDraft(
        id=uuid4(), conversation_id=body.conversation_id, owner_id=actor.id, version=1
    )
    fill(db, actor, row, body, manifest, now)
    db.add(row)
    return CommandResult(row.id, row.version)


def edit(
    db: Session,
    actor: Account,
    id: UUID,
    body: DraftEdit,
    manifest: Manifest,
    now: datetime,
) -> CommandResult:
    row = own_draft(db, actor, id, lock=True)
    draft_scope(db, actor, row.conversation_id)
    if row.ticket_id is not None or row.version != body.expectedVersion:
        raise TicketCommandRejected(409, "STALE_VERSION")
    row.version += 1
    fill(db, actor, row, body, manifest, now)
    return CommandResult(id, row.version)


def preview(
    db: Session, actor: Account, id: UUID, now: datetime, version: int | None = None
) -> DraftView:
    row = own_draft(db, actor, id)
    draft_scope(db, actor, row.conversation_id)
    if (
        row.payload is None
        or row.expires_at <= now
        or (version is not None and row.version != version)
    ):
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    return DraftView(
        id=id,
        version=row.version,
        preview_digest=row.digest,
        expires_at=row.expires_at,
        ticket=TicketCreate.model_validate(row.payload),
        priority=str(row.intake["priority"]),
        team_id=UUID(str(row.intake["team_id"])),
        files=[
            FilePreview(
                filename=str(name),
                media_type=str(media),
                size_bytes=int(size),
                sha256=str(hash_value),
            )
            for name, media, size, hash_value in row.files
        ],
    )


def confirm(
    db: Session,
    actor: Account,
    id: UUID,
    body: DraftConfirm,
    manifest: Manifest,
    reservation: tuple[PrivateStorage, UUID, dict[UUID, bytes]] | None,
    clock: Clock,
) -> CommandResult:
    row = own_draft(db, actor, id, lock=True)
    if row.version != body.expectedVersion or row.digest != body.preview_digest:
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    manifest_digest = sha256(
        json.dumps(manifest, separators=(",", ":")).encode()
    ).hexdigest()
    if row.ticket_id is not None:
        if row.intake.get("manifest_digest") != manifest_digest:
            raise TicketCommandRejected(409, "STALE_PREVIEW")
        return CommandResult(row.ticket_id, 1)
    draft_scope(db, actor, row.conversation_id)
    if (
        row.payload is None
        or row.expires_at <= read_utc(clock)
        or row.files != manifest
        or row.digest != digest(row)
    ):
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    ticket = TicketCreate.model_validate(row.payload)
    if intake_snapshot(db, actor, ticket) != row.intake:
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    if bool(manifest) != (reservation is not None):
        raise TicketCommandRejected(503, "UNAVAILABLE")
    result = create_text_ticket(db, Actor("user", actor.id), ticket, clock)
    created = db.get_one(Ticket, result.id)
    if (
        str(created.team_id) != row.intake["team_id"]
        or created.priority != row.intake["priority"]
        or created.sla_policy_version != row.intake["sla_policy_version"]
    ):
        raise TicketCommandRejected(409, "STALE_PREVIEW")
    if reservation is not None:
        storage, batch, objects = reservation
        bind(db, actor, storage, batch, result.id, None, objects)
    row.ticket_id = result.id
    row.payload = None
    row.files = []
    row.intake = {"manifest_digest": manifest_digest}
    return result


def outcome(
    db: Session,
    actor: Account,
    id: UUID,
    now: datetime,
    expected_ticket: UUID | None = None,
) -> TicketPublic:
    draft = own_draft(db, actor, id)
    if draft.ticket_id is None or (
        expected_ticket is not None and draft.ticket_id != expected_ticket
    ):
        raise TicketCommandRejected(404, "NOT_FOUND")
    ticket = db.get(Ticket, draft.ticket_id)
    if ticket is None or ticket.requester_id != actor.id:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return public_ticket(ticket, now)


def purge_expired_drafts(db: Session, now: datetime) -> None:
    closed = select(Conversation.id).where(Conversation.deleted_at.is_not(None))
    db.execute(
        delete(TicketDraft).where(
            TicketDraft.ticket_id.is_(None),
            or_(
                TicketDraft.expires_at <= now,
                TicketDraft.conversation_id.is_(None),
                TicketDraft.conversation_id.in_(closed),
            ),
        )
    )
