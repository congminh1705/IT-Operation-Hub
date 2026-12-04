"""Audience-bound ticket context and non-mutating composer handoff."""

import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import Account
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.conversation import conversation_access
from app.modules.tickets.models import TicketComment

from .storage import ChatTurn, Conversation


@dataclass(frozen=True)
class TicketSnapshot:
    id: UUID
    version: int
    excerpt: str
    digest: str


def snapshot(
    db: Session, actor: Account, chat: Conversation, action: str
) -> TicketSnapshot:
    if chat.ticket_id is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    ticket, internal = conversation_access(db, actor, chat.ticket_id)
    if (chat.visibility == "INTERNAL" or action == "reply_draft") and not internal:
        raise TicketCommandRejected(404, "NOT_FOUND")
    if action == "reply_draft" and ticket.status in {"Closed", "Cancelled"}:
        raise TicketCommandRejected(409, "TICKET_READ_ONLY")
    query = select(TicketComment).where(TicketComment.ticket_id == ticket.id)
    if chat.visibility == "PUBLIC":
        query = query.where(TicketComment.visibility == "PUBLIC")
    comments = list(
        db.scalars(
            query.order_by(
                TicketComment.created_at.desc(), TicketComment.id.desc()
            ).limit(6)
        )
    )
    excerpt = f"Ticket: {ticket.code}\nStatus: {ticket.status}\nTitle: {ticket.title}\nDescription: {ticket.description[:600]}"
    if comments:
        excerpt += "\n" + "\n".join(
            f"{item.visibility}: {item.content[:300]}" for item in reversed(comments)
        )
    digest = sha256(
        json.dumps(
            [
                chat.visibility,
                ticket.version,
                excerpt,
                [
                    (
                        str(item.id),
                        item.visibility,
                        sha256(item.content.encode()).hexdigest(),
                    )
                    for item in comments
                ],
            ],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    return TicketSnapshot(ticket.id, ticket.version, excerpt, digest)


def validated_snapshot(
    db: Session,
    actor: Account,
    chat: Conversation,
    turn: ChatTurn,
) -> TicketSnapshot | None:
    if len(turn.references) != 1 or len(turn.references[0]) != 5:
        return None
    marker, action, identifier, version, digest = turn.references[0]
    if marker != "ticket_assist" or action not in ("summary", "reply_draft"):
        return None
    try:
        current = snapshot(db, actor, chat, str(action))
    except TicketCommandRejected:
        return None
    return (
        current
        if (str(current.id), current.version, current.digest)
        == (identifier, version, digest)
        else None
    )


class DraftInsertion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turn_id: UUID
    visibility: Literal["PUBLIC", "INTERNAL"]
    composer_text: str = Field(max_length=10000)


class DraftHandoff(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: UUID
    visibility: Literal["PUBLIC", "INTERNAL"]
    content: str
    expected_composer_text: Literal[""] = ""
    submit_path: str
