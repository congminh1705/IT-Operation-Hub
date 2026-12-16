"""Project committed automation intents inside the outbox transaction."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.models import DomainEvent
from app.modules.auth.models import Account
from app.modules.automation.affected_work import affected_tasks
from app.modules.automation.policies import AutomationPolicy, PolicyScope, live_grant
from app.modules.automation.proposals import (
    ExceptionProposal,
    ExceptionSnapshot,
    Impact,
    VersionReference,
    store_exception_snapshot,
)
from app.modules.automation.re_evaluation import current_evaluation
from app.modules.notifications.service import persist
from app.modules.organization.team_scope import lock_team_configuration
from app.modules.tickets.models import Ticket
from app.modules.work_management.feasibility import task_candidates
from app.modules.work_management.models import PlanVersion, WorkTask
from app.modules.workforce.models import WorkforceSkills
from app.workers.delivery import Effect

REVIEW = "automation.exception_review"
REMINDER = "operations.deadline_reminder"


def follow_up(db: Session, event: DomainEvent, *, clock: Clock) -> Effect:
    reminder = event.event_type == "automation.deadline_reminder_requested"
    if (
        (not reminder and event.event_type != "automation.exception_review_requested")
        or event.aggregate_type != "work_task"
        or event.schema_version != 1
        or not event.causation_id
    ):
        return {"status": "not_applicable"}
    parent = db.get(DomainEvent, event.causation_id)
    if not parent:
        return {"status": "missing_source"}
    lock_team_configuration(db)
    item = next(
        (
            x
            for x in affected_tasks(db, parent, lock_source=True)
            if x.id == event.aggregate_id and x.version == event.aggregate_version
        ),
        None,
    )
    if not item:
        return {"status": "stale"}
    now = read_utc(clock)
    policy = db.get(
        AutomationPolicy, UUID(str(event.payload["policy_id"])), with_for_update=True
    )
    if (
        not policy
        or policy.version != event.payload["policy_version"]
        or str(policy.grantor_id) != event.payload["grantor_id"]
    ):
        return {"status": "stale"}
    scope = PolicyScope.model_validate(policy.scope)
    task = db.get_one(WorkTask, item.id, with_for_update=True, populate_existing=True)
    ticket = db.get_one(Ticket, item.ticket_id)
    plan = db.get_one(PlanVersion, item.plan_id)
    if (
        task.version != item.version
        or task.team_id not in scope.team_ids
        or ticket.priority not in scope.priorities
        or plan.workflow_version_id != policy.workflow_version_id
        or not live_grant(db, policy, scope, now)
    ):
        return {"status": "unavailable"}
    if reminder:
        recipient = (
            task.assignee_id
            if scope.reminder_recipient == "assignee"
            else policy.grantor_id
        )
        if (
            not recipient
            or str(recipient) != event.payload["assignee_id"]
            or "deadline_reminder" not in scope.actions
            or parent.event_type not in {"ticket.sla_risk", "ticket.risk_changed"}
        ):
            return {"status": "stale"}
        return {
            "notifications": persist(
                db, f"deadline:{event.id}", recipient, "sla", "ticket", ticket.id, now
            )
        }
    context = current_evaluation(db, item, now, risk=False)
    if (
        context is None
        or context.policy_id != policy.id
        or context.keep_current_reservation
    ):
        return {"status": "not_required"}
    if (
        ("reassign" if task.assignee_id else "assign") not in scope.actions
        or task.assignment_locked
        or task.status not in ("To Do", "Ready")
        or str((ticket.workflow_context or {}).get("workflow_type", "")).casefold()
        == "account_creation"
    ):
        return {"status": "manual_review"}
    # A task lock serializes duplicate review requests from different triggers.
    existing = db.scalar(
        select(ExceptionProposal).where(
            ExceptionProposal.ticket_id == ticket.id,
            ExceptionProposal.snapshot["task"].contains(
                {"id": str(task.id), "version": task.version}
            ),
            ExceptionProposal.snapshot["policy"].contains(
                {"id": str(policy.id), "version": policy.version}
            ),
            ExceptionProposal.decision_status == "Pending",
            ExceptionProposal.expires_at > now,
        )
    )
    if existing:
        return {"proposal_id": str(existing.id)}
    actor = db.get_one(Account, policy.grantor_id)
    candidates = task_candidates(db, actor, task.id, "general", now).candidates
    if not candidates:
        return {"status": "no_feasible_candidate"}
    best = min(candidates, key=lambda c: (c.allocations[-1].ends_at, c.account_id))
    workforce = [VersionReference(id=best.account_id, version=best.workforce_version)]
    if task.assignee_id and task.assignee_id != best.account_id:
        old = db.get(WorkforceSkills, task.assignee_id)
        if not old:
            return {"status": "missing_workforce"}
        workforce.append(VersionReference(id=task.assignee_id, version=old.version))
    before = Impact(
        assignee_id=task.assignee_id,
        team_id=task.team_id,
        minutes=task.remaining_minutes,
    )
    snapshot = ExceptionSnapshot(
        ticket=VersionReference(id=ticket.id, version=ticket.version),
        plan=VersionReference(id=plan.id, version=plan.version),
        task=VersionReference(id=task.id, version=task.version),
        policy=VersionReference(id=policy.id, version=policy.version),
        workforce=tuple(workforce),
        sources=(
            VersionReference(id=parent.id, version=parent.aggregate_version),
            VersionReference(id=event.id, version=event.aggregate_version),
        ),
        before=before,
        proposed=before.model_copy(update={"assignee_id": best.account_id}),
        proposed_slots=tuple(best.allocations),
        reason="capacity",
        impact_summary=f"{ticket.code} · Đề xuất phân công {task.remaining_minutes} phút theo lịch còn trống",
    )
    row = store_exception_snapshot(
        db, snapshot, now + timedelta(hours=24), clock=lambda: now
    )
    return {"proposal_id": str(row.id)}
