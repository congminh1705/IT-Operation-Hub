"""Re-evaluate affected work through the assignment and exception gates."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import cast
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult, run_idempotent
from app.infrastructure.database import Database
from app.infrastructure.events import Actor, SafeFacts, Target, enqueue_event
from app.infrastructure.models import DomainEvent
from app.modules.auth.models import Account
from app.modules.automation.action_outcomes import remember_assignment_refusal
from app.modules.automation.affected_work import (
    RE_EVALUATION_EVENT,
    RISK_EVENTS,
    AffectedTask,
    affected_tasks,
)
from app.modules.automation.candidate_ranking import rank_assignment_candidates
from app.modules.automation.execution import AssignmentSnapshot, prepare_assignment
from app.modules.automation.execution_delivery import run_assignment_delivery
from app.modules.automation.policies import (
    AutomationPolicy,
    PolicyScope,
    Priority,
    commit_policy_effect,
    live_grant,
)
from app.modules.automation.provider import ProviderInput, ProviderResult
from app.modules.organization.team_scope import lock_team_configuration
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.allocation import active_slots, validate_reservation
from app.modules.work_management.feasibility import eligible_candidate, task_candidates
from app.modules.work_management.models import PlanVersion, WorkTask
from app.modules.workforce.calendar import Interval
from app.workers.delivery import Effect, Handler

PURPOSE = "automation.affected_work"


@dataclass(frozen=True)
class Evaluation:
    actor_id: UUID
    policy_id: UUID
    policy_version: int
    workflow_id: UUID
    team_id: UUID
    priority: Priority
    recipient_id: UUID | None
    assignee_id: UUID | None
    candidates: tuple[UUID, ...]
    keep_current_reservation: bool


def current_evaluation(
    db: Session,
    item: AffectedTask,
    now: datetime,
    *,
    risk: bool,
) -> Evaluation | None:
    task = db.get(WorkTask, item.id, populate_existing=True)
    ticket = db.get(Ticket, item.ticket_id, populate_existing=True)
    plan = db.get(PlanVersion, item.plan_id, populate_existing=True)
    if (
        task is None
        or task.version != item.version
        or ticket is None
        or plan is None
        or plan.workflow_version_id is None
    ):
        return None
    matching = []
    for policy in db.scalars(
        select(AutomationPolicy).where(
            AutomationPolicy.workflow_version_id == plan.workflow_version_id,
            AutomationPolicy.enabled.is_(True),
        )
    ):
        scope = PolicyScope.model_validate(policy.scope)
        if (
            task.team_id in scope.team_ids
            and ticket.priority in scope.priorities
            and live_grant(db, policy, scope, now)
        ):
            matching.append((policy, scope))
    if len(matching) != 1:
        return None

    policy, scope = matching[0]
    actor = db.get_one(Account, policy.grantor_id)
    protected = task.assignment_locked or task.status not in {"To Do", "Ready"}
    action = "assign" if task.assignee_id is None else "reassign"
    candidates: tuple[UUID, ...] = ()
    workflow_type = (ticket.workflow_context or {}).get("workflow_type")
    account_work = (
        isinstance(workflow_type, str)
        and workflow_type.casefold() == "account_creation"
    )
    if (
        not protected
        and not risk
        and action in scope.actions
        and scope.assignment_limit > 0
        and not account_work
    ):
        page = task_candidates(db, actor, task.id, "general", now)
        candidates = tuple(candidate.account_id for candidate in page.candidates)
    recipient = None
    if risk and "deadline_reminder" in scope.actions:
        recipient = (
            task.assignee_id if scope.reminder_recipient == "assignee" else actor.id
        )
    keep_current_reservation = False
    if (
        task.assignee_id is not None
        and not protected
        and not risk
        and not account_work
        and eligible_candidate(
            db, task, db.get_one(Account, task.assignee_id), "general", now
        )
    ):
        existing = active_slots(db, task)
        try:
            validate_reservation(
                db,
                task,
                task.assignee_id,
                [
                    Interval(starts_at=row.starts_at, ends_at=row.ends_at)
                    for row in existing
                ],
                task.remaining_minutes,
                now,
                existing,
            )
        except TicketCommandRejected:
            # Feasibility in a different slot does not preserve an invalid reservation.
            pass
        else:
            keep_current_reservation = True
    return Evaluation(
        actor.id,
        policy.id,
        policy.version,
        policy.workflow_version_id,
        task.team_id,
        cast(Priority, ticket.priority),
        recipient,
        task.assignee_id,
        candidates,
        keep_current_reservation,
    )


def intent_for(event: DomainEvent, item: AffectedTask, operation: str) -> UUID:
    return uuid5(
        NAMESPACE_URL,
        f"itoh:{event.aggregate_type}:{event.aggregate_id}:{event.aggregate_version}:{item.id}:{operation}",
    )


def enqueue_reminder(
    database: Database,
    event: DomainEvent,
    item: AffectedTask,
    context: Evaluation,
    clock: Clock,
) -> bool:
    with database.transaction() as db:
        lock_team_configuration(db)
        if item not in affected_tasks(db, event, lock_source=True):
            return False

        def apply(session: Session) -> None:
            enqueue_event(
                session,
                actor=Actor("user", context.actor_id),
                target=Target("work_task", item.id),
                event_type="automation.deadline_reminder_requested",
                schema_version=1,
                aggregate_version=item.version,
                correlation_id=event.correlation_id,
                causation_id=event.id,
                handlers=("operations.deadline_reminder",),
                facts=SafeFacts(
                    version=item.version,
                    assignee_id=context.recipient_id,
                    policy_id=context.policy_id,
                    policy_version=context.policy_version,
                    grantor_id=context.actor_id,
                ),
                clock=clock,
            )

        return commit_policy_effect(
            db,
            context.policy_id,
            intent_for(event, item, "deadline_reminder"),
            context.policy_version,
            context.workflow_id,
            context.team_id,
            context.priority,
            "deadline_reminder",
            clock,
            apply,
            task_id=item.id,
            recipient_id=context.recipient_id,
        )


def request_review(
    database: Database,
    event: DomainEvent,
    item: AffectedTask,
    context: Evaluation,
    clock: Clock,
) -> bool:
    def authorize(db: Session, result: CommandResult | None) -> None:
        lock_team_configuration(db)
        now = read_utc(clock)
        policy = db.get(
            AutomationPolicy,
            context.policy_id,
            with_for_update=True,
            populate_existing=True,
        )
        if policy is None or policy.version != context.policy_version:
            raise TicketCommandRejected(409, "STALE_EXECUTION_SNAPSHOT")
        if item not in affected_tasks(db, event, lock_source=True) or not live_grant(
            db, policy, PolicyScope.model_validate(policy.scope), now
        ):
            raise TicketCommandRejected(409, "STALE_EXECUTION_SNAPSHOT")

    created = False

    def execute(db: Session) -> CommandResult:
        nonlocal created
        created = True
        enqueue_event(
            db,
            actor=Actor("user", context.actor_id),
            target=Target("work_task", item.id),
            event_type="automation.exception_review_requested",
            schema_version=1,
            aggregate_version=item.version,
            correlation_id=event.correlation_id,
            causation_id=event.id,
            handlers=("automation.exception_review",),
            facts=SafeFacts(
                version=item.version,
                active=item.locked,
                reason_provided=True,
                policy_id=context.policy_id,
                policy_version=context.policy_version,
                grantor_id=context.actor_id,
            ),
            clock=clock,
        )
        return CommandResult(item.id, item.version)

    run_idempotent(
        database,
        actor_id=context.actor_id,
        operation="automation.exception_review",
        key=str(intent_for(event, item, "review")),
        payload={"task_id": str(item.id), "version": item.version},
        authorize=authorize,
        execute=execute,
        clock=clock,
    )
    return created


def source_is_current(db: Session, *, event: DomainEvent, item: AffectedTask) -> bool:
    return item in affected_tasks(db, event, lock_source=True)


type ReplanGenerator = Callable[[UUID, ProviderInput], Awaitable[ProviderResult]]


def proposal_for_affected_task(
    database: Database,
    event: DomainEvent,
    item: AffectedTask,
    context: Evaluation,
    clock: Clock,
    generate: ReplanGenerator | None,
    *,
    fallback: bool = False,
) -> AssignmentSnapshot | None:
    if generate is None:
        return prepare_assignment(
            database,
            actor_id=context.actor_id,
            task_id=item.id,
            policy_id=context.policy_id,
            candidate_id=context.candidates[0],
            work_kind="general",
            clock=clock,
        )
    intent = intent_for(event, item, "replan_proposal")
    try:
        ranked = asyncio.run(
            rank_assignment_candidates(
                database,
                actor_id=context.actor_id,
                task_id=item.id,
                policy_id=context.policy_id,
                clock=clock,
                generate=partial(generate, intent),
                expected_candidates=frozenset(context.candidates),
            )
        )
    except TicketCommandRejected as exc:
        if fallback and exc.code == "CANDIDATE_RANKING_UNAVAILABLE":
            return proposal_for_affected_task(
                database, event, item, context, clock, None
            )
        return None
    if not isinstance(ranked, tuple) or any(
        entry.candidate_id not in context.candidates for entry in ranked
    ):
        return None
    return ranked[0]


def affected_work_handler(
    database: Database,
    clock: Clock,
    *,
    generate: ReplanGenerator | None = None,
    local_ranker: Callable[[UUID, tuple[UUID, ...]], ReplanGenerator | None]
    | None = None,
) -> Handler:
    def evaluate(db: Session, event: DomainEvent) -> Effect:
        items = affected_tasks(db, event)
        risk = event.event_type in (RISK_EVENTS | {RE_EVALUATION_EVENT})
        assigned = reminders = exceptions = 0
        for item in items:
            try:
                with database.session() as fresh:
                    if item not in affected_tasks(fresh, event):
                        continue
                    context = current_evaluation(
                        fresh, item, read_utc(clock), risk=risk
                    )
                if context is None:
                    continue
                if (
                    risk
                    and event.event_type in {"ticket.sla_risk", "ticket.risk_changed"}
                    and context.recipient_id is not None
                ):
                    reminders += enqueue_reminder(database, event, item, context, clock)
                if context.keep_current_reservation:
                    continue
                if context.candidates:
                    ranker = (
                        local_ranker(item.id, context.candidates)
                        if local_ranker
                        else generate
                    )
                    snapshot = proposal_for_affected_task(
                        database,
                        event,
                        item,
                        context,
                        clock,
                        ranker,
                        fallback=local_ranker is not None,
                    )
                    if snapshot is None:
                        exceptions += request_review(
                            database, event, item, context, clock
                        )
                        continue
                    if (
                        snapshot.task_version != item.version
                        or snapshot.policy_version != context.policy_version
                    ):
                        continue
                    intent_id = intent_for(event, item, "assignment")
                    result = run_assignment_delivery(
                        database,
                        intent_id,
                        snapshot,
                        clock,
                        source_current=partial(
                            source_is_current, event=event, item=item
                        ),
                        source_event_id=event.id,
                    )
                    if result["status"] == "succeeded":
                        assigned += 1
                        continue
                    if isinstance(status := result["status"], str):
                        remember_assignment_refusal(
                            database,
                            intent_id,
                            event.id,
                            item.id,
                            context.team_id,
                            status,
                            read_utc(clock),
                        )
                exceptions += request_review(database, event, item, context, clock)
            except TicketCommandRejected:
                continue
        return {
            "selected": len(items),
            "assigned": assigned,
            "reminders": reminders,
            "exceptions": exceptions,
        }

    return evaluate
