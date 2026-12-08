from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import DateTime, ForeignKey, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import Actor, SafeFacts, Target, write_audit
from app.infrastructure.models import AuditLog, Base
from app.modules.auth.models import Account
from app.modules.automation.workflows import WorkflowVersion
from app.modules.organization.containment import work_is_held
from app.modules.organization.models import Team
from app.modules.organization.team_scope import (
    effective_team_ids,
    lock_team_configuration,
)
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import PlanCarryover, PlanVersion, WorkTask

type PolicyAction = Literal["assign", "reassign", "deadline_reminder"]
type Priority = Literal["P1", "P2", "P3", "P4"]


class AutomationPolicy(Base):
    __tablename__ = "automation_policy"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    workflow_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("workflow_template_version.id")
    )
    grantor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))
    version: Mapped[int]
    enabled: Mapped[bool]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scope: Mapped[dict[str, object]] = mapped_column(JSONB)


class PolicyEffect(Base):
    __tablename__ = "automation_policy_effect"

    policy_id: Mapped[UUID] = mapped_column(
        ForeignKey("automation_policy.id"), primary_key=True
    )
    intent_id: Mapped[UUID] = mapped_column(primary_key=True)
    allowance: Mapped[str]
    task_id: Mapped[UUID | None]
    recipient_id: Mapped[UUID | None]
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PolicyScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    publish_onboarding_clarification: bool = Field(default=False, strict=True)
    activate_onboarding_plan: bool = Field(default=False, strict=True)

    team_ids: list[UUID] = Field(min_length=1, max_length=50)
    priorities: list[Priority] = Field(min_length=1, max_length=4)
    actions: list[PolicyAction] = Field(min_length=1, max_length=3)
    assignment_limit: int = Field(default=0, ge=0, le=2_147_483_647, strict=True)
    reminder_limit: int = Field(default=0, ge=0, le=2_147_483_647, strict=True)
    reminder_interval_minutes: int | None = Field(
        default=None, gt=0, le=2_147_483_647, strict=True
    )
    reminder_recipient: Literal["assignee", "manager"] | None = None

    @model_validator(mode="after")
    def check_scope(self) -> "PolicyScope":
        if any(
            len(values) != len(set(values))
            for values in (self.team_ids, self.priorities, self.actions)
        ):
            raise ValueError("Duplicate policy scope")
        if "deadline_reminder" in self.actions and (
            self.reminder_interval_minutes is None or self.reminder_recipient is None
        ):
            raise ValueError("Reminder scope requires interval and recipient")
        return self


class PolicyCreate(PolicyScope):
    workflow_version_id: UUID
    starts_at: AwareDatetime
    expires_at: AwareDatetime

    @model_validator(mode="after")
    def check_window(self) -> "PolicyCreate":
        if self.starts_at >= self.expires_at:
            raise ValueError("Invalid policy interval")
        return self


class PolicyState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedVersion: int = Field(gt=0, strict=True)
    enabled: bool = Field(strict=True)
    scope: PolicyScope | None = None


class AutomationPolicyView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    version: int
    workflow_version_id: UUID
    grantor_id: UUID
    starts_at: datetime
    expires_at: datetime
    enabled: bool
    workflow_published: bool
    available: bool
    assistant_available: bool
    scope: PolicyScope


class AutomationPolicyPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AutomationPolicyView]
    total: int
    page: int
    page_size: int


def authority(db: Session, actor: Account, teams: list[UUID]) -> bool:
    if not actor.active or actor.role not in MANAGEMENT:
        return False
    active = set(
        db.scalars(select(Team.id).where(Team.id.in_(teams), Team.active.is_(True)))
    )
    return active == set(teams) and (
        actor.role == "ADMIN" or active <= set(effective_team_ids(db, actor.id))
    )


def published(db: Session, version_id: UUID) -> bool:
    workflow = db.get(WorkflowVersion, version_id)
    return workflow is not None and workflow.published_at is not None


def live_grant(
    db: Session, row: AutomationPolicy, scope: PolicyScope, now: datetime
) -> bool:
    grantor = db.get(Account, row.grantor_id, populate_existing=True)
    return (
        row.enabled
        and row.starts_at <= now < row.expires_at
        and grantor is not None
        and authority(db, grantor, scope.team_ids)
        and published(db, row.workflow_version_id)
    )


def allow_effect(
    db: Session,
    policy_id: UUID,
    version: int,
    workflow_id: UUID,
    team_id: UUID,
    priority: Priority,
    action: PolicyAction,
    committed_count: int,
    clock: Clock,
) -> bool:
    """Internal gate. Caller supplies the committed count under the transaction lock."""
    row = db.get(
        AutomationPolicy, policy_id, with_for_update=True, populate_existing=True
    )
    if row is None or row.version != version or row.workflow_version_id != workflow_id:
        return False
    scope = PolicyScope.model_validate(row.scope)
    limit = (
        scope.reminder_limit
        if action == "deadline_reminder"
        else scope.assignment_limit
    )
    return (
        team_id in scope.team_ids
        and priority in scope.priorities
        and action in scope.actions
        and 0 <= committed_count < limit
        and live_grant(db, row, scope, read_utc(clock))
    )


def reminder_allowed(
    db: Session,
    policy: AutomationPolicy,
    task_id: UUID,
    recipient_id: UUID,
    team_id: UUID,
    priority: Priority,
    now: datetime,
) -> bool:
    scope = PolicyScope.model_validate(policy.scope)
    task = db.get(WorkTask, task_id, populate_existing=True)
    if task is None or task.team_id != team_id or task.status in ("Done", "Cancelled"):
        return False
    origin = db.get(PlanVersion, task.plan_version_id)
    if origin is None or origin.workflow_version_id != policy.workflow_version_id:
        return False
    ticket = db.get(Ticket, origin.ticket_id, populate_existing=True)
    if (
        ticket is None
        or ticket.team_id != team_id
        or ticket.priority != priority
        or ticket.status in ("Closed", "Cancelled")
    ):
        return False
    effective = db.scalar(
        select(PlanVersion.id).where(
            PlanVersion.ticket_id == ticket.id, PlanVersion.state == "Effective"
        )
    )
    if effective is None or (
        effective != origin.id and db.get(PlanCarryover, (effective, task.id)) is None
    ):
        return False
    recipient = db.get(Account, recipient_id, populate_existing=True)
    if recipient is None or not recipient.active:
        return False
    if scope.reminder_recipient == "assignee":
        if task.assignee_id != recipient_id or team_id not in effective_team_ids(
            db, recipient_id
        ):
            return False
    elif (
        scope.reminder_recipient != "manager"
        or recipient_id != policy.grantor_id
        or not authority(db, recipient, [team_id])
    ):
        return False
    if scope.reminder_interval_minutes is None:
        return False
    last = db.scalar(
        select(func.max(PolicyEffect.committed_at)).where(
            PolicyEffect.policy_id == policy.id,
            PolicyEffect.allowance == "reminder",
            PolicyEffect.task_id == task_id,
            PolicyEffect.recipient_id == recipient_id,
        )
    )
    return last is None or now - last >= timedelta(
        minutes=scope.reminder_interval_minutes
    )


def assignment_allowed(
    db: Session,
    policy: AutomationPolicy,
    task_id: UUID,
    expected: int,
    team_id: UUID,
    priority: Priority,
    action: PolicyAction,
) -> bool:
    task = db.get(WorkTask, task_id)
    origin = db.get(PlanVersion, task.plan_version_id) if task else None
    if origin is None:
        return False
    ticket = db.get(
        Ticket, origin.ticket_id, with_for_update=True, populate_existing=True
    )
    effective = db.scalar(
        select(PlanVersion)
        .where(
            PlanVersion.ticket_id == origin.ticket_id, PlanVersion.state == "Effective"
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    task = db.get(WorkTask, task_id, with_for_update=True, populate_existing=True)
    if (
        ticket is None
        or ticket.team_id != team_id
        or ticket.priority != priority
        or ticket.status in {"Closed", "Cancelled"}
        or effective is None
        or effective.workflow_version_id != policy.workflow_version_id
        or task is None
        or task.version != expected
        or task.team_id != team_id
        or task.assignment_locked
        or work_is_held(db, "task", task.id)
        or task.status not in {"To Do", "Ready"}
        or (
            effective.id != task.plan_version_id
            and db.get(PlanCarryover, (effective.id, task.id)) is None
        )
    ):
        return False
    if action == "assign":
        return task.assignee_id is None
    if task.assignee_id is None:
        return False
    last_assignment = db.scalar(
        select(AuditLog.action)
        .where(
            AuditLog.target_type == "work_task",
            AuditLog.target_id == task.id,
            AuditLog.action.in_(
                (
                    "task.assigned",
                    "task.assignment_overridden",
                    "task.assignment_compensated",
                    "task.assignment_automated",
                )
            ),
        )
        .order_by(
            AuditLog.before_after_redacted["after"]["version"].as_integer().desc(),
            AuditLog.id.desc(),
        )
        .limit(1)
    )
    return last_assignment == "task.assignment_automated"


def commit_policy_effect(
    db: Session,
    policy_id: UUID,
    intent_id: UUID,
    version: int,
    workflow_id: UUID,
    team_id: UUID,
    priority: Priority,
    action: PolicyAction,
    clock: Clock,
    apply: Callable[[Session], None],
    *,
    task_id: UUID | None = None,
    recipient_id: UUID | None = None,
    expected_task_version: int | None = None,
) -> bool:
    """Apply one internal domain effect and its usage record in the same transaction."""
    lock_team_configuration(db)
    row = db.get(
        AutomationPolicy, policy_id, with_for_update=True, populate_existing=True
    )
    if row is None or db.get(PolicyEffect, (policy_id, intent_id)) is not None:
        return False
    allowance = "reminder" if action == "deadline_reminder" else "assignment"
    count = (
        db.scalar(
            select(func.count())
            .select_from(PolicyEffect)
            .where(
                PolicyEffect.policy_id == policy_id, PolicyEffect.allowance == allowance
            )
        )
        or 0
    )
    now = read_utc(clock)
    if not allow_effect(
        db,
        policy_id,
        version,
        workflow_id,
        team_id,
        priority,
        action,
        count,
        lambda: now,
    ):
        return False
    if action == "deadline_reminder" and (
        task_id is None
        or recipient_id is None
        or not reminder_allowed(db, row, task_id, recipient_id, team_id, priority, now)
    ):
        return False
    if action != "deadline_reminder" and (
        task_id is None
        or expected_task_version is None
        or not assignment_allowed(
            db, row, task_id, expected_task_version, team_id, priority, action
        )
    ):
        return False
    with db.begin_nested():
        db.add(
            PolicyEffect(
                policy_id=policy_id,
                intent_id=intent_id,
                allowance=allowance,
                task_id=task_id,
                recipient_id=recipient_id,
                committed_at=now,
            )
        )
        db.flush()
        apply(db)
    return True


def audit_policy(
    db: Session, actor: Account, row: AutomationPolicy, action: str, clock: Clock
) -> None:
    write_audit(
        db,
        actor=Actor("user", actor.id),
        target=Target("automation_policy", row.id),
        action=action,
        before=SafeFacts(),
        after=SafeFacts(version=row.version, active=row.enabled),
        clock=clock,
    )


def create_policy(
    db: Session, actor: Account, body: PolicyCreate, clock: Clock
) -> CommandResult:
    if not authority(db, actor, body.team_ids):
        raise TicketCommandRejected(403, "FORBIDDEN")
    if not published(db, body.workflow_version_id) or body.expires_at <= read_utc(
        clock
    ):
        raise TicketCommandRejected(422, "INVALID_POLICY_SOURCE")
    scope = body.model_dump(mode="json", include=set(PolicyScope.model_fields))
    row = AutomationPolicy(
        id=uuid4(),
        version=1,
        enabled=False,
        workflow_version_id=body.workflow_version_id,
        grantor_id=actor.id,
        starts_at=body.starts_at,
        expires_at=body.expires_at,
        scope=scope,
    )
    db.add(row)
    audit_policy(db, actor, row, "policy.created", clock)
    return CommandResult(row.id, row.version)


def scoped_policy(
    db: Session, actor: Account, policy_id: UUID, *, lock: bool = False
) -> AutomationPolicy:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    row = db.get(
        AutomationPolicy, policy_id, with_for_update=lock, populate_existing=lock
    )
    if row is None or (actor.role != "ADMIN" and row.grantor_id != actor.id):
        raise TicketCommandRejected(404, "NOT_FOUND")
    if actor.role != "ADMIN" and not authority(
        db, actor, PolicyScope.model_validate(row.scope).team_ids
    ):
        raise TicketCommandRejected(403, "FORBIDDEN")
    return row


def set_policy_state(
    db: Session, actor: Account, policy_id: UUID, body: PolicyState, clock: Clock
) -> CommandResult:
    row = scoped_policy(db, actor, policy_id, lock=True)
    if row.version != body.expectedVersion:
        raise TicketCommandRejected(409, "STALE_VERSION")
    grantor = db.get(Account, row.grantor_id, populate_existing=True)
    scope = PolicyScope.model_validate(row.scope)
    if body.scope is not None:
        if (
            not authority(db, actor, body.scope.team_ids)
            or grantor is None
            or not authority(db, grantor, body.scope.team_ids)
        ):
            raise TicketCommandRejected(403, "FORBIDDEN")
        scope = body.scope
        row.scope = scope.model_dump(mode="json")
    if body.enabled and (
        grantor is None
        or not authority(db, grantor, scope.team_ids)
        or not published(db, row.workflow_version_id)
        or row.expires_at <= read_utc(clock)
    ):
        raise TicketCommandRejected(409, "POLICY_UNAVAILABLE")
    row.enabled = body.enabled
    row.version += 1
    audit_policy(db, actor, row, "policy.state_changed", clock)
    return CommandResult(row.id, row.version)


def get_policy(
    db: Session,
    actor: Account,
    policy_id: UUID,
    clock: Clock,
    *,
    assistant_available: bool = False,
) -> AutomationPolicyView:
    row = scoped_policy(db, actor, policy_id)
    scope = PolicyScope.model_validate(row.scope)
    ready = (
        scope.assignment_limit > 0
        and ("assign" in scope.actions or "reassign" in scope.actions)
        or scope.reminder_limit > 0
        and "deadline_reminder" in scope.actions
    )
    return AutomationPolicyView(
        id=row.id,
        version=row.version,
        workflow_version_id=row.workflow_version_id,
        grantor_id=row.grantor_id,
        starts_at=row.starts_at,
        expires_at=row.expires_at,
        enabled=row.enabled,
        workflow_published=published(db, row.workflow_version_id),
        assistant_available=assistant_available,
        available=ready and live_grant(db, row, scope, read_utc(clock)),
        scope=scope,
    )


def list_policies(
    db: Session,
    actor: Account,
    page: int,
    page_size: int,
    clock: Clock,
    *,
    assistant_available: bool = False,
) -> AutomationPolicyPage:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    query = select(AutomationPolicy).order_by(AutomationPolicy.id)
    if actor.role != "ADMIN":
        query = query.where(AutomationPolicy.grantor_id == actor.id)
    visible = [
        row
        for row in db.scalars(query)
        if actor.role == "ADMIN"
        or authority(db, actor, PolicyScope.model_validate(row.scope).team_ids)
    ]
    offset = (page - 1) * page_size
    return AutomationPolicyPage(
        items=[
            get_policy(
                db, actor, row.id, clock, assistant_available=assistant_available
            )
            for row in visible[offset : offset + page_size]
        ],
        total=len(visible),
        page=page,
        page_size=page_size,
    )
