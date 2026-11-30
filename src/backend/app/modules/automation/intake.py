"""Evaluate onboarding inputs from the confirmed ticket and current inventory."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.models import DomainEvent, Scalar
from app.modules.assets.planning import PlanningInventoryRequest, preview_inventory
from app.modules.auth.models import Account
from app.modules.automation.policies import AutomationPolicy, PolicyScope, live_grant
from app.modules.tickets.assignment import TicketCommandRejected, lock_ticket
from app.modules.tickets.conversation import (
    CommentCreate,
    conversation_access,
    create_comment,
)
from app.modules.tickets.intake import IntakeContext
from app.modules.tickets.models import TicketComment

type IntakeIssue = Literal[
    "employees", "configuration", "quantity", "deadline", "inventory"
]


@dataclass(frozen=True)
class OnboardingIntake:
    ticket_id: UUID
    ticket_version: int
    issues: tuple[IntakeIssue, ...]
    inventory_snapshot: str | None

    @property
    def eligible(self) -> bool:
        return not self.issues


def validate_onboarding(
    db: Session, actor: Account, ticket_id: UUID, clock: Clock
) -> OnboardingIntake:
    ticket, internal = conversation_access(db, actor, ticket_id)
    if not internal:
        raise TicketCommandRejected(403, "FORBIDDEN")
    context = IntakeContext.model_validate(ticket.workflow_context or {})
    issues: list[IntakeIssue] = []
    if not context.employees:
        issues.append("employees")
    if context.machine_count is None or context.machine_count > 10000:
        issues.append("quantity")
    if context.deadline is None or context.deadline <= read_utc(clock):
        issues.append("deadline")

    snapshot = None
    if context.device_configuration is None:
        issues.append("configuration")
    elif "quantity" not in issues:
        try:
            request = PlanningInventoryRequest.model_validate(
                {
                    "team_id": ticket.team_id,
                    "asset_type": context.device_configuration,
                    "requested_quantity": context.machine_count,
                }
            )
        except ValidationError:
            issues.append("configuration")
        else:
            inventory = preview_inventory(db, actor, request, clock)
            snapshot = inventory.source_snapshot
            if inventory.clarification_required:
                issues.append("inventory")
    return OnboardingIntake(ticket.id, ticket.version, tuple(issues), snapshot)


CLARIFICATION_PROMPTS: dict[IntakeIssue, str] = {
    "employees": "Provide the employee list.",
    "configuration": "Provide the required device configuration.",
    "quantity": "Confirm the number of devices needed.",
    "deadline": "Provide a future handover deadline with a time zone.",
    "inventory": "Confirm whether a different device configuration or quantity is acceptable.",
}


def publish_onboarding_clarification(
    db: Session, actor: Account, ticket_id: UUID, clock: Clock, *, expected_version: int
) -> UUID | None:
    """Reevaluate under the ticket lock and publish only validated prompts."""
    ticket = lock_ticket(db, ticket_id)
    db.refresh(ticket)
    if actor.id == ticket.requester_id:
        raise TicketCommandRejected(403, "FORBIDDEN")
    intake = validate_onboarding(db, actor, ticket_id, clock)
    if intake.eligible:
        if intake.ticket_version != expected_version:
            raise TicketCommandRejected(409, "STALE_TICKET_VERSION")
        return None
    content = "Onboarding clarification required:\n" + "\n".join(
        CLARIFICATION_PROMPTS[issue] for issue in intake.issues
    )
    existing = db.scalar(
        select(TicketComment.id)
        .where(
            TicketComment.ticket_id == ticket_id,
            TicketComment.visibility == "PUBLIC",
            TicketComment.author_id != ticket.requester_id,
            TicketComment.content == content,
        )
        .order_by(TicketComment.created_at, TicketComment.id)
        .limit(1)
    )
    if existing is not None:
        return existing
    if intake.ticket_version != expected_version:
        raise TicketCommandRejected(409, "STALE_TICKET_VERSION")
    return create_comment(
        db, actor, ticket_id, CommentCreate(content=content, visibility="PUBLIC"), clock
    ).id


def evaluate_ticket_event(
    db: Session, event: DomainEvent, clock: Clock
) -> dict[str, Scalar]:
    if (event.event_type, event.aggregate_type, event.schema_version) != (
        "ticket.created",
        "ticket",
        1,
    ):
        return {"status": "not_applicable"}
    ticket = lock_ticket(db, event.aggregate_id)
    context = IntakeContext.model_validate(ticket.workflow_context or {})
    if (
        context.workflow_type or ""
    ).casefold() != "onboarding" or context.workflow_version_id is None:
        return {"status": "not_applicable"}
    if ticket.version != event.aggregate_version or ticket.status in {
        "Closed",
        "Cancelled",
    }:
        return {"status": "stale"}
    policies = db.scalars(
        select(AutomationPolicy)
        .where(
            AutomationPolicy.workflow_version_id == context.workflow_version_id,
            AutomationPolicy.enabled.is_(True),
        )
        .order_by(AutomationPolicy.id)
        .with_for_update()
    )
    for policy in policies:
        scope = PolicyScope.model_validate(policy.scope)
        if (
            scope.publish_onboarding_clarification
            and ticket.team_id in scope.team_ids
            and ticket.priority in scope.priorities
            and live_grant(db, policy, scope, read_utc(clock))
            and policy.grantor_id != ticket.requester_id
        ):
            actor = db.get_one(Account, policy.grantor_id)
            comment = publish_onboarding_clarification(
                db, actor, ticket.id, clock, expected_version=event.aggregate_version
            )
            return {
                "status": "clarification" if comment else "eligible",
                "policy_id": str(policy.id),
            }
    return {"status": "no_grant"}
