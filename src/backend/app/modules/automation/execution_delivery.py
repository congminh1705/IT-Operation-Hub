"""Adapt deterministic assignment results to the existing bounded outbox worker."""

from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock
from app.infrastructure.commands import IdempotencyConflict
from app.infrastructure.database import Database
from app.infrastructure.models import DomainEvent
from app.modules.automation.execution import AssignmentSnapshot, execute_assignment
from app.modules.tickets.assignment import TicketCommandRejected
from app.workers.delivery import Effect, Handler

TRANSIENT_SQLSTATES = frozenset({"40001", "40P01", "55P03", "57P01"})
INFEASIBLE = frozenset(
    {
        "INELIGIBLE_CANDIDATE",
        "INELIGIBLE_ASSIGNEE",
        "MISSING_VERIFIED_SKILLS",
        "UNKNOWN_CAPACITY",
        "INSUFFICIENT_CAPACITY",
        "SLOT_UNAVAILABLE",
        "INCOMPLETE_ALLOCATION",
        "INVALID_ALLOCATION_WINDOW",
        "DEADLINE_UNAVAILABLE",
        "PREDECESSORS_INCOMPLETE",
    }
)
STALE = frozenset(
    {
        "STALE_EXECUTION_SNAPSHOT",
        "STALE_VERSION",
        "STALE_WORKFORCE_VERSION",
        "ASSIGNMENT_UNAVAILABLE",
        "EXECUTION_POLICY_CONFLICT",
        "TASK_READ_ONLY",
        "HANDOVER_PENDING",
        "TEAM_HANDOVER_REQUIRED",
    }
)


def run_assignment_delivery(
    database: Database,
    intent_id: UUID,
    snapshot: AssignmentSnapshot,
    clock: Clock,
    *,
    source_current: Callable[[Session], bool] | None = None,
    source_event_id: UUID | None = None,
) -> Effect:
    """Return a safe stored terminal result or raise for a bounded DB retry."""
    try:
        result = (
            execute_assignment(database, intent_id, snapshot, clock)
            if source_current is None and source_event_id is None
            else execute_assignment(
                database,
                intent_id,
                snapshot,
                clock,
                source_current=source_current,
                source_event_id=source_event_id,
            )
        )
    except IdempotencyConflict:
        return {
            "status": "conflict",
            "reason": "INTENT_DIGEST_CONFLICT",
            "next": "escalate",
        }
    except TicketCommandRejected as exc:
        if exc.status in (401, 403, 404):
            return {
                "status": "denied",
                "reason": "ACCESS_OR_POLICY_DENIED",
                "next": "escalate",
            }
        if exc.code in INFEASIBLE:
            return {"status": "infeasible", "reason": exc.code, "next": "re_evaluate"}
        if exc.code in STALE:
            return {"status": "stale", "reason": exc.code, "next": "re_evaluate"}
        return {"status": "failed", "reason": "COMMAND_REJECTED", "next": "escalate"}
    except SQLAlchemyError as exc:
        if isinstance(exc, DBAPIError):
            sqlstate = getattr(exc.orig, "sqlstate", None)
            if (
                exc.connection_invalidated
                or sqlstate in TRANSIENT_SQLSTATES
                or (isinstance(sqlstate, str) and sqlstate.startswith("08"))
            ):
                raise
        return {"status": "failed", "reason": "STORAGE_ERROR", "next": "escalate"}

    return {"status": "succeeded", "task_id": str(result.id), "version": result.version}


def assignment_delivery_handler(
    database: Database,
    resolve: Callable[[Session, DomainEvent], tuple[UUID, AssignmentSnapshot]],
    clock: Clock,
) -> Handler:
    """Bind a trusted producer's persisted intent resolver to WF-05 delivery."""

    def handle(session: Session, event: DomainEvent) -> Effect:
        intent_id, snapshot = resolve(session, event)
        return run_assignment_delivery(database, intent_id, snapshot, clock)

    return handle
