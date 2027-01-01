"""Run python -m tests.test_sla_pressure for a CPU-only timing comparison."""

from datetime import UTC, datetime, timedelta
from timeit import repeat

import pytest

from app.modules.sla.projection import project_sla, sla_pressure
from app.modules.tickets.models import Ticket

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def sample(seconds: int, responded: bool, paused: bool) -> Ticket:
    return Ticket(
        priority="P2",
        status="Pending" if paused else "Open",
        created_at=NOW - timedelta(seconds=seconds),
        resolution_started_at=NOW - timedelta(seconds=seconds),
        first_response_at=NOW if responded else None,
        response_used_seconds=seconds if responded else 0,
        resolution_used_seconds=0,
        resolution_paused=paused,
        adjustment_revision=0,
        sla_snapshot={
            f"P{i}": {"response_seconds": 100, "resolution_seconds": 200}
            for i in range(1, 5)
        },
    )


def reference(ticket: Ticket) -> str:
    sla = project_sla(ticket, NOW)
    clocks = (
        (sla.resolution,) if sla.first_response_at else (sla.response, sla.resolution)
    )
    if any(c.threshold == 100 for c in clocks):
        return "BREACHED"
    return "AT_RISK" if any(c.threshold == 80 for c in clocks) else "WITHIN_TARGET"


@pytest.mark.parametrize("seconds", [0, 79, 80, 99, 100, 159, 160, 199, 200])
@pytest.mark.parametrize("responded", [True, False])
@pytest.mark.parametrize("paused", [True, False])
def test_pressure(seconds: int, responded: bool, paused: bool) -> None:
    ticket = sample(seconds, responded, paused)
    assert sla_pressure(ticket, NOW) == reference(ticket)


if __name__ == "__main__":
    ticket = sample(80, False, False)
    for fn in (lambda: reference(ticket), lambda: sla_pressure(ticket, NOW)):
        print(min(repeat(fn, number=10000, repeat=3)))
