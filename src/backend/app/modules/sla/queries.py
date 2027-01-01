"""PostgreSQL counterpart of sla_pressure for unfinished tickets only."""

from datetime import datetime

from sqlalchemy import ColumnElement, Numeric, case, cast, extract, func, literal

from app.modules.tickets.models import Ticket

UNFINISHED_TICKETS = ("New", "Open", "In Progress", "Pending")


def unfinished_pressure(now: datetime) -> ColumnElement[str]:
    """Use whole seconds and the ticket snapshot, independent of current policy."""

    def elapsed(start: ColumnElement[datetime]) -> ColumnElement[int]:
        return func.greatest(0, func.floor(extract("epoch", literal(now) - start)))

    response = elapsed(Ticket.created_at.expression)
    resolution = Ticket.resolution_used_seconds + case(
        (Ticket.resolution_paused | (Ticket.status == "Pending"), 0),
        else_=elapsed(Ticket.resolution_started_at.expression),
    )

    # Truncate each non-negative percentage with PostgreSQL div(). A
    # simple CASE evaluates the two JSON limits only once per row.
    def percentage(seconds: ColumnElement[int], key: str) -> ColumnElement[int]:
        budget = cast(
            func.jsonb_extract_path_text(Ticket.sla_snapshot, Ticket.priority, key),
            Numeric,
        )
        return func.div(seconds * 100, budget)

    current = func.greatest(
        case(
            (
                Ticket.first_response_at.is_(None),
                percentage(response, "response_seconds"),
            ),
            else_=0,
        ),
        percentage(resolution, "resolution_seconds"),
    )
    # [0,80), [80,100), [100,+infinity)
    return case(
        {0: "WITHIN_TARGET", 1: "AT_RISK"},
        value=func.width_bucket(current, 80, 100, 1),
        else_="BREACHED",
    )
