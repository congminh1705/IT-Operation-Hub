"""Small server-owned read allowlist. Results never enter the provider context."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.assets.catalog import require_visible_asset
from app.modules.auth.models import Account
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.read import TicketAccess, get_ticket


@dataclass(frozen=True)
class LookupResult:
    text: str
    path: str
    version: int


def lookup(
    db: Session,
    actor: Account,
    kind: str,
    identifier: UUID,
    context_ticket: UUID | None,
) -> LookupResult | None:
    if kind == "ticket":
        if context_ticket is not None and context_ticket != identifier:
            return None
        ticket = get_ticket(db, TicketAccess.resolve(db, actor), identifier)
        if ticket is None:
            return None
        return LookupResult(
            f"Ticket {ticket.code}: {ticket.status}.",
            f"/api/v1/tickets/{identifier}",
            ticket.version,
        )
    if kind != "asset":
        return None
    try:
        asset = require_visible_asset(db, actor, identifier)
    except TicketCommandRejected as exc:
        if exc.status not in {403, 404}:
            raise
        return None
    return LookupResult(
        f"Asset {asset.code}: {asset.state}.",
        f"/api/v1/assets/{identifier}",
        asset.version,
    )
