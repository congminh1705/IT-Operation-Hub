"""Rank scoped candidates and route the chosen snapshot through the executor."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult, run_idempotent
from app.infrastructure.database import Database
from app.infrastructure.events import Actor, AuditReason, SafeFacts, Target, write_audit
from app.modules.automation.execution import (
    AssignmentSnapshot,
    execute_assignment,
    read_snapshot,
    scoped_actor,
)
from app.modules.automation.provider import (
    Proposal,
    ProviderInput,
    ProviderResult,
    SourceInput,
)
from app.modules.organization.team_scope import lock_team_configuration
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.work_management.feasibility import task_candidates


@dataclass(frozen=True)
class CandidateShortage:
    task_id: UUID
    task_version: int
    failure_counts: tuple[tuple[str, int], ...]
    audit_id: UUID | None = None


async def rank_assignment_candidates(
    database: Database,
    *,
    actor_id: UUID,
    task_id: UUID,
    policy_id: UUID,
    clock: Clock,
    generate: Callable[[ProviderInput], Awaitable[ProviderResult]],
    expected_candidates: frozenset[UUID] | None = None,
) -> tuple[AssignmentSnapshot, ...] | CandidateShortage:
    now = read_utc(clock)
    with database.session() as db:
        actor, _ = scoped_actor(db, actor_id, task_id)
        page = task_candidates(db, actor, task_id, "general", now)
        if expected_candidates is not None and expected_candidates != frozenset(
            c.account_id for c in page.candidates
        ):
            raise TicketCommandRejected(409, "STALE_EXECUTION_SNAPSHOT")
        if not page.candidates:
            return CandidateShortage(
                task_id, page.task_version, tuple(sorted(page.infeasible.items()))
            )
        shortlist = sorted(
            page.candidates,
            key=lambda candidate: (
                candidate.allocations[-1].ends_at,
                candidate.account_id,
            ),
        )[:12]
        snapshots = {
            uuid4(): read_snapshot(
                db,
                actor_id=actor_id,
                task_id=task_id,
                policy_id=policy_id,
                candidate_id=candidate.account_id,
                work_kind="general",
                clock=lambda: now,
            )
            for candidate in shortlist
        }
    request = ProviderInput(
        mode="background",
        operation="generation",
        response_profile="candidate_ranking",
        instruction="Rank the aliases by increasing completion time. Copy each sources[].id UUID exactly into candidate_order and source_ids. Set kind to proposal. Never shorten, infer, or replace UUIDs. Use only the supplied schedule evidence.",
        sources=tuple(
            SourceInput(
                id=alias,
                version=snapshot.workforce_version,
                excerpt=f"Completion in minutes: {int((snapshot.slots[-1].ends_at - now).total_seconds() / 60)}",
            )
            for alias, snapshot in snapshots.items()
        ),
    )
    result = await generate(request)
    output = result.output
    if result.status != "succeeded" or not isinstance(output, Proposal):
        raise TicketCommandRejected(422, "CANDIDATE_RANKING_UNAVAILABLE")
    return validate_ranking(output, snapshots)


def validate_ranking(
    output: Proposal, snapshots: dict[UUID, AssignmentSnapshot]
) -> tuple[AssignmentSnapshot, ...]:
    """Only accept an evidenced permutation in feasible completion order."""
    order = output.candidate_order
    if (
        output.kind != "proposal"
        or output.plan is not None
        or order is None
        or len(order) != len(snapshots)
        or set(order) != snapshots.keys()
        or len(output.source_ids) != len(snapshots)
        or set(output.source_ids) != snapshots.keys()
    ):
        raise TicketCommandRejected(422, "INVALID_CANDIDATE_RANKING")
    ranked = tuple(snapshots[alias] for alias in order)
    completion_times = [snapshot.slots[-1].ends_at for snapshot in ranked]
    if completion_times != sorted(completion_times):
        raise TicketCommandRejected(422, "UNSUPPORTED_CANDIDATE_RANKING")
    return ranked


async def rank_and_assign(
    database: Database,
    intent_id: UUID,
    *,
    actor_id: UUID,
    task_id: UUID,
    policy_id: UUID,
    clock: Clock,
    generate: Callable[[ProviderInput], Awaitable[ProviderResult]],
) -> CommandResult | CandidateShortage:
    ranking = await rank_assignment_candidates(
        database,
        actor_id=actor_id,
        task_id=task_id,
        policy_id=policy_id,
        clock=clock,
        generate=generate,
    )
    if isinstance(ranking, CandidateShortage):

        def authorize(db: Session, replay: CommandResult | None) -> None:
            lock_team_configuration(db)
            scoped_actor(db, actor_id, task_id)

        def record(db: Session) -> CommandResult:
            actor, _ = scoped_actor(db, actor_id, task_id)
            page = task_candidates(db, actor, task_id, "general", read_utc(clock))
            if (
                page.candidates
                or page.task_version != ranking.task_version
                or tuple(sorted(page.infeasible.items())) != ranking.failure_counts
            ):
                raise TicketCommandRejected(409, "STALE_EXECUTION_SNAPSHOT")
            audit_id = write_audit(
                db,
                actor=Actor("user", actor_id),
                action="task.assignment_shortage",
                target=Target("task", task_id),
                before=SafeFacts(),
                after=SafeFacts(
                    version=page.task_version,
                    reason_code=AuditReason.CAPACITY,
                    infeasible_candidates=sum(page.infeasible.values()),
                ),
                clock=clock,
            )
            return CommandResult(audit_id, page.task_version)

        receipt = run_idempotent(
            database,
            actor_id=actor_id,
            operation="automation.assignment_shortage",
            key=str(intent_id),
            payload={
                "task_id": str(task_id),
                "version": ranking.task_version,
                "failure_counts": dict(ranking.failure_counts),
            },
            authorize=authorize,
            execute=record,
            clock=clock,
        )
        return CandidateShortage(
            task_id, ranking.task_version, ranking.failure_counts, receipt.id
        )
    return execute_assignment(database, intent_id, ranking[0], clock)
