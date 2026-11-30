"""Validate model-selected workflow steps before creating any work."""

from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.database import Database
from app.modules.auth.models import Account
from app.modules.automation.intake import validate_onboarding
from app.modules.automation.policies import (
    AutomationPolicy,
    PolicyScope,
    authority,
    live_grant,
)
from app.modules.automation.provider import (
    Proposal,
    ProviderInput,
    ProviderResult,
    SourceInput,
)
from app.modules.automation.workflows import WorkflowStep, get_version
from app.modules.tickets.assignment import TicketCommandRejected, lock_ticket
from app.modules.tickets.intake import IntakeContext
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import PlanVersion
from app.modules.work_management.plans import PlanActivation, activate_plan
from app.modules.work_management.service import (
    ManualPlanCreate,
    ManualTaskInput,
    PlanDependencyInput,
    create_manual_plan,
    ordered_plan_nodes,
)
from app.modules.workforce.calendar import Interval


class SourcedPlanProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_version: int = Field(ge=1, strict=True)
    workflow_version_id: UUID
    inventory_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")
    step_indices: list[Annotated[int, Field(ge=0, strict=True)]] = Field(
        min_length=1, max_length=50
    )
    dependencies: list[PlanDependencyInput] = Field(max_length=1225)


async def generate_sourced_plan(
    database: Database,
    actor_id: UUID,
    ticket_id: UUID,
    clock: Clock,
    generate: Callable[[ProviderInput], Awaitable[ProviderResult]],
) -> SourcedPlanProposal:
    """Use the configured budgeted generator without holding a database transaction."""
    with database.session() as db:
        actor = db.get_one(Account, actor_id)
        intake = validate_onboarding(db, actor, ticket_id, clock)
        ticket = db.get_one(Ticket, ticket_id)
        context = IntakeContext.model_validate(ticket.workflow_context or {})
        workflow_id = context.workflow_version_id
        if (
            not intake.eligible
            or intake.inventory_snapshot is None
            or workflow_id is None
            or (context.workflow_type or "").casefold() != "onboarding"
        ):
            raise TicketCommandRejected(422, "INELIGIBLE_PLAN_SOURCE")
        workflow = get_version(db, actor, workflow_id)
        if workflow.published_at is None:
            raise TicketCommandRejected(422, "UNPUBLISHED_PLAN_SOURCE")
        edges = [
            (edge.task_index, edge.predecessor_index)
            for edge in workflow.content.dependencies
        ]
        edge_chunks = [str(edges[i : i + 200]) for i in range(0, len(edges), 200)] or [
            "[]"
        ]
        request = ProviderInput(
            mode="background",
            operation="generation",
            response_profile="plan",
            instruction="Return a plan citing both source IDs. Include all step indices and required dependency pairs. Each pair is [task index, predecessor index].",
            sources=(
                SourceInput(
                    id=ticket_id,
                    version=intake.ticket_version,
                    excerpt="Confirmed onboarding request with verified inventory.",
                ),
                *(
                    SourceInput(
                        id=workflow_id,
                        version=workflow.version,
                        excerpt=f"Published step indices: 0 to {len(workflow.content.steps) - 1}. Required edges in this chunk: {chunk}",
                    )
                    for chunk in edge_chunks
                ),
            ),
        )
    result = await generate(request)
    if result.status != "succeeded" or not isinstance(result.output, Proposal):
        raise TicketCommandRejected(422, "PLAN_PROPOSAL_UNAVAILABLE")
    proposal = proposal_from_model(
        result.output,
        ticket_id=ticket_id,
        ticket_version=intake.ticket_version,
        workflow_version_id=workflow_id,
        inventory_snapshot=intake.inventory_snapshot,
    )
    with database.session() as db:
        validate_sourced_plan(
            db, db.get_one(Account, actor_id), ticket_id, proposal, clock
        )
    return proposal


def validate_sourced_plan(
    db: Session,
    actor: Account,
    ticket_id: UUID,
    proposal: SourcedPlanProposal,
    clock: Clock,
) -> tuple[WorkflowStep, ...]:
    intake = validate_onboarding(db, actor, ticket_id, clock)
    if (
        proposal.ticket_version != intake.ticket_version
        or proposal.inventory_snapshot != intake.inventory_snapshot
    ):
        raise TicketCommandRejected(409, "STALE_PLAN_SOURCE")
    ticket = db.get_one(Ticket, ticket_id)
    context = IntakeContext.model_validate(ticket.workflow_context or {})
    if (
        not intake.eligible
        or (context.workflow_type or "").casefold() != "onboarding"
        or context.workflow_version_id != proposal.workflow_version_id
    ):
        raise TicketCommandRejected(422, "INELIGIBLE_PLAN_SOURCE")
    workflow = get_version(db, actor, proposal.workflow_version_id)
    if workflow.published_at is None:
        raise TicketCommandRejected(422, "UNPUBLISHED_PLAN_SOURCE")
    steps = workflow.content.steps
    indices = proposal.step_indices
    if sorted(indices) != list(range(len(steps))):
        raise TicketCommandRejected(422, "INVALID_WORKFLOW_STEPS")
    ordered_plan_nodes(len(indices), proposal.dependencies)
    proposed_edges = {
        (indices[edge.task_index], indices[edge.predecessor_index])
        for edge in proposal.dependencies
    }
    required_edges = {
        (edge.task_index, edge.predecessor_index)
        for edge in workflow.content.dependencies
    }
    if required_edges != proposed_edges:
        raise TicketCommandRejected(422, "WORKFLOW_PLAN_MISMATCH")
    return tuple(steps[index] for index in indices)


def proposal_from_model(
    output: Proposal,
    *,
    ticket_id: UUID,
    ticket_version: int,
    workflow_version_id: UUID,
    inventory_snapshot: str,
) -> SourcedPlanProposal:
    if (
        output.kind != "proposal"
        or output.plan is None
        or set(output.source_ids) != {ticket_id, workflow_version_id}
    ):
        raise TicketCommandRejected(422, "INVALID_PLAN_SOURCES")
    return SourcedPlanProposal(
        ticket_version=ticket_version,
        workflow_version_id=workflow_version_id,
        inventory_snapshot=inventory_snapshot,
        step_indices=list(output.plan.step_indices),
        dependencies=[
            PlanDependencyInput(task_index=task, predecessor_index=predecessor)
            for task, predecessor in output.plan.dependencies
        ],
    )


def persist_sourced_plan(
    db: Session,
    actor: Account,
    ticket_id: UUID,
    proposal: SourcedPlanProposal,
    *,
    policy_id: UUID,
    policy_version: int,
    slots: list[Interval],
    clock: Clock,
) -> PlanVersion:
    """Persist a validated draft and activate only within the current policy grant."""
    ticket = lock_ticket(db, ticket_id)
    db.refresh(ticket)
    current_actor = db.get(Account, actor.id, populate_existing=True)
    if current_actor is None or not authority(db, current_actor, [ticket.team_id]):
        raise TicketCommandRejected(403, "FORBIDDEN")
    steps = validate_sourced_plan(db, current_actor, ticket_id, proposal, clock)
    if len(steps) != len(slots):
        raise TicketCommandRejected(422, "INVALID_PLAN_WINDOWS")
    tasks = [
        ManualTaskInput(**step.model_dump(), **slot.model_dump())
        for step, slot in zip(steps, slots, strict=True)
    ]
    if any(
        tasks[e.task_index].starts_at < tasks[e.predecessor_index].ends_at
        for e in proposal.dependencies
    ):
        raise TicketCommandRejected(422, "INVALID_PLAN_WINDOWS")
    policy = db.get(
        AutomationPolicy, policy_id, with_for_update=True, populate_existing=True
    )
    scope = PolicyScope.model_validate(policy.scope) if policy else None
    effective = db.scalar(
        select(PlanVersion.id).where(
            PlanVersion.ticket_id == ticket_id, PlanVersion.state == "Effective"
        )
    )
    can_activate = (
        effective is None
        and policy is not None
        and scope is not None
        and policy.version == policy_version
        and policy.workflow_version_id == proposal.workflow_version_id
        and scope.activate_onboarding_plan
        and ticket.team_id in scope.team_ids
        and ticket.priority in scope.priorities
        and live_grant(db, policy, scope, read_utc(clock))
    )
    indexed_tasks = dict(zip(proposal.step_indices, tasks, strict=True))
    dependencies = [
        PlanDependencyInput(
            task_index=proposal.step_indices[e.task_index],
            predecessor_index=proposal.step_indices[e.predecessor_index],
        )
        for e in proposal.dependencies
    ]
    context = IntakeContext.model_validate(ticket.workflow_context or {})
    now = read_utc(clock)
    if context.deadline is None or any(
        task.starts_at < now or task.ends_at > context.deadline for task in tasks
    ):
        raise TicketCommandRejected(422, "INVALID_PLAN_WINDOWS")
    with db.begin_nested():
        result = create_manual_plan(
            db,
            current_actor,
            ticket_id,
            ManualPlanCreate(
                expectedVersion=proposal.ticket_version,
                workflow_version_id=proposal.workflow_version_id,
                goal=context.goal or "Onboarding",
                tasks=[indexed_tasks[i] for i in range(len(tasks))],
                dependencies=dependencies,
            ),
            clock,
        )
        version = db.get_one(PlanVersion, result.id)
        if can_activate:
            activate_plan(
                db,
                current_actor,
                version.plan_id,
                PlanActivation(
                    plan_version_id=version.id,
                    expectedVersion=proposal.ticket_version,
                    expected_effective_version_id=None,
                ),
                clock,
            )
    return version


async def generate_and_persist_sourced_plan(
    database: Database,
    actor_id: UUID,
    ticket_id: UUID,
    *,
    policy_id: UUID,
    policy_version: int,
    slots: list[Interval],
    clock: Clock,
    generate: Callable[[ProviderInput], Awaitable[ProviderResult]],
) -> UUID:
    proposal = await generate_sourced_plan(
        database, actor_id, ticket_id, clock, generate
    )
    with database.transaction() as db:
        version = persist_sourced_plan(
            db,
            db.get_one(Account, actor_id),
            ticket_id,
            proposal,
            policy_id=policy_id,
            policy_version=policy_version,
            slots=slots,
            clock=clock,
        )
        return version.id
