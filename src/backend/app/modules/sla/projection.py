from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from app.modules.sla.policy import Priority, PriorityBudgets
from app.modules.tickets.models import Ticket, TicketSLABreach

type ClockLabel = Literal[
    "within_target", "at_risk", "breached", "paused", "responded", "resolved", "stopped"
]


class ClockView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    elapsed_seconds: int
    budget_seconds: int
    label: ClockLabel
    breached: bool
    threshold: Literal[80, 100] | None


class BreachView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adjustment_revision: int
    clock_type: str
    detected_at: datetime
    crossed_at: datetime | None


class SLAView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response_used_seconds: int = Field(ge=0)
    resolution_used_seconds: int = Field(ge=0)
    resolution_paused: bool
    first_response_at: datetime | None
    adjustment_revision: int = Field(ge=0)
    response: ClockView
    resolution: ClockView
    breach_history: list[BreachView]


def show_clock(elapsed: int, budget: int, override: ClockLabel | None) -> ClockView:
    threshold: Literal[80, 100] | None
    threshold = (
        100 if elapsed >= budget else 80 if elapsed * 100 >= budget * 80 else None
    )
    label: ClockLabel = (
        "breached"
        if threshold == 100
        else "at_risk"
        if threshold == 80
        else "within_target"
    )
    return ClockView(
        elapsed_seconds=elapsed,
        budget_seconds=budget,
        label=override or label,
        breached=threshold == 100,
        threshold=threshold,
    )


def project_sla(
    ticket: Ticket, now: datetime, history: tuple[TicketSLABreach, ...] = ()
) -> SLAView:
    budget = PriorityBudgets.model_validate(ticket.sla_snapshot).for_priority(
        cast(Priority, ticket.priority)
    )
    terminal = ticket.status in ("Resolved", "Closed", "Cancelled")
    response_label: ClockLabel | None = None
    response = ticket.response_used_seconds
    if ticket.first_response_at is not None:
        response_label = "responded"
    elif terminal:
        response_label = "stopped"
    else:
        response = max(0, int((now - ticket.created_at).total_seconds()))
    resolution_label: ClockLabel | None = None
    resolution = ticket.resolution_used_seconds
    if terminal:
        resolution_label = "stopped" if ticket.status == "Cancelled" else "resolved"
    elif ticket.resolution_paused or ticket.status == "Pending":
        resolution_label = "paused"
    else:
        resolution += max(0, int((now - ticket.resolution_started_at).total_seconds()))
    return SLAView(
        response_used_seconds=ticket.response_used_seconds,
        resolution_used_seconds=ticket.resolution_used_seconds,
        resolution_paused=ticket.resolution_paused,
        first_response_at=ticket.first_response_at,
        adjustment_revision=ticket.adjustment_revision,
        response=show_clock(response, budget.response_seconds, response_label),
        resolution=show_clock(resolution, budget.resolution_seconds, resolution_label),
        breach_history=[
            BreachView(
                adjustment_revision=row.adjustment_revision,
                clock_type=row.clock_type,
                detected_at=row.detected_at,
                crossed_at=row.crossed_at,
            )
            for row in history
        ],
    )
