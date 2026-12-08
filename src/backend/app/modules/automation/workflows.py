from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import Actor, SafeFacts, Target, write_audit
from app.infrastructure.models import Base
from app.modules.auth.models import Account
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected
from app.modules.work_management.models import PlanVersion, WorkTask
from app.modules.work_management.service import (
    ManualPlanCreate,
    PlanDependencyInput,
    ordered_plan_nodes,
    task_query,
)
from app.modules.workforce.models import Skill
from app.modules.workforce.skills import catalog_scope


class WorkflowTemplate(Base):
    __tablename__ = "workflow_template"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))


class WorkflowVersion(Base):
    __tablename__ = "workflow_template_version"
    __table_args__ = (UniqueConstraint("template_id", "version"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    template_id: Mapped[UUID] = mapped_column(ForeignKey("workflow_template.id"))
    version: Mapped[int]
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    verified_by: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[UUID | None] = mapped_column(ForeignKey("auth_account.id"))


class WorkflowStep(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=180)
    estimated_minutes: int = Field(gt=0, le=2_147_483_647, strict=True)
    effort_evidence_ref: str = Field(min_length=1, max_length=120)
    effort_evidence_version: int = Field(gt=0, le=2_147_483_647, strict=True)
    required_skill_ids: list[UUID] = Field(max_length=50)


class WorkflowDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    template_id: UUID | None = None
    expectedVersion: int = Field(default=0, ge=0, strict=True)
    title: str = Field(min_length=1, max_length=180)
    steps: list[WorkflowStep] = Field(min_length=1, max_length=50)
    dependencies: list[PlanDependencyInput] = Field(
        default_factory=list, max_length=1225
    )


class WorkflowVersionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    template_id: UUID
    version: int
    content: WorkflowDraft
    verified_by: UUID
    verified_at: datetime
    published_at: datetime | None
    published_by: UUID | None


class WorkflowVersionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[WorkflowVersionView]
    total: int
    page: int
    page_size: int


def list_versions(
    db: Session, actor: Account, page: int, page_size: int
) -> WorkflowVersionPage:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    query = select(WorkflowVersion.id).join(
        WorkflowTemplate, WorkflowTemplate.id == WorkflowVersion.template_id
    )
    if actor.role != "ADMIN":
        query = query.where(WorkflowTemplate.owner_id == actor.id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    ids = db.scalars(
        query.order_by(WorkflowVersion.verified_at.desc(), WorkflowVersion.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return WorkflowVersionPage(
        items=[get_version(db, actor, id) for id in ids],
        total=total,
        page=page,
        page_size=page_size,
    )


def validate_draft(db: Session, actor: Account, body: WorkflowDraft) -> None:
    ordered_plan_nodes(len(body.steps), body.dependencies)
    if chr(0) in body.title or any(
        chr(0) in step.title
        or chr(0) in step.effort_evidence_ref
        or not any(ch.isalnum() for ch in step.effort_evidence_ref)
        or len(step.required_skill_ids) != len(set(step.required_skill_ids))
        for step in body.steps
    ):
        raise TicketCommandRejected(422, "INVALID_WORKFLOW_EVIDENCE")
    skills = {skill for step in body.steps for skill in step.required_skill_ids}
    if skills and skills != set(
        db.scalars(
            select(Skill.id).where(Skill.id.in_(skills), catalog_scope(db, actor))
        )
    ):
        raise TicketCommandRejected(422, "UNKNOWN_SKILL")


def require_owner(actor: Account, template: WorkflowTemplate) -> None:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    if actor.role != "ADMIN" and template.owner_id != actor.id:
        raise TicketCommandRejected(404, "NOT_FOUND")


def create_draft(
    db: Session, actor: Account, body: WorkflowDraft, clock: Clock
) -> CommandResult:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    if body.template_id is None:
        if body.expectedVersion != 0:
            raise TicketCommandRejected(409, "STALE_VERSION")
        template = WorkflowTemplate(id=uuid4(), owner_id=actor.id)
    else:
        stored = db.get(WorkflowTemplate, body.template_id, with_for_update=True)
        if stored is None:
            raise TicketCommandRejected(404, "NOT_FOUND")
        template = stored
        require_owner(actor, template)
        latest = db.scalar(
            select(WorkflowVersion.version)
            .where(WorkflowVersion.template_id == template.id)
            .order_by(WorkflowVersion.version.desc())
            .limit(1)
        )
        if latest != body.expectedVersion:
            raise TicketCommandRejected(409, "STALE_VERSION")
    validate_draft(db, actor, body)
    if body.template_id is None:
        db.add(template)
        db.flush()
    draft = WorkflowVersion(
        id=uuid4(),
        template_id=template.id,
        version=body.expectedVersion + 1,
        content=body.model_dump(mode="json"),
        verified_by=actor.id,
        verified_at=read_utc(clock),
    )
    db.add(draft)
    return CommandResult(draft.id, draft.version)


def get_version(db: Session, actor: Account, version_id: UUID) -> WorkflowVersionView:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    row = db.get(WorkflowVersion, version_id)
    template = db.get(WorkflowTemplate, row.template_id) if row else None
    if row is None or template is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    require_owner(actor, template)
    return WorkflowVersionView(
        id=row.id,
        template_id=row.template_id,
        version=row.version,
        content=WorkflowDraft.model_validate(row.content),
        verified_by=row.verified_by,
        verified_at=row.verified_at,
        published_at=row.published_at,
        published_by=row.published_by,
    )


class WorkflowPublish(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedVersion: int = Field(gt=0, strict=True)


def publish_version(
    db: Session, actor: Account, version_id: UUID, body: WorkflowPublish, clock: Clock
) -> CommandResult:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    row = db.get(WorkflowVersion, version_id)
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    template = db.get(WorkflowTemplate, row.template_id, with_for_update=True)
    assert template is not None
    require_owner(actor, template)
    row = db.get(
        WorkflowVersion, version_id, with_for_update=True, populate_existing=True
    )
    assert row is not None
    latest = db.scalar(
        select(WorkflowVersion.version)
        .where(WorkflowVersion.template_id == template.id)
        .order_by(WorkflowVersion.version.desc())
        .limit(1)
    )
    if (
        row.published_at is not None
        or row.version != body.expectedVersion
        or latest != row.version
    ):
        raise TicketCommandRejected(409, "STALE_WORKFLOW_DRAFT")
    validate_draft(db, actor, WorkflowDraft.model_validate(row.content))
    now = read_utc(clock)
    row.published_at = now
    row.published_by = actor.id
    write_audit(
        db,
        actor=Actor("user", actor.id),
        target=Target("workflow_template", template.id),
        action="workflow.published",
        before=SafeFacts(),
        after=SafeFacts(version=row.version),
        clock=lambda: now,
    )
    return CommandResult(row.id, row.version)


class WorkflowExecutionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    version: int
    title: str


def validate_plan_template(db: Session, actor: Account, plan: ManualPlanCreate) -> None:
    assert plan.workflow_version_id is not None
    version = get_version(db, actor, plan.workflow_version_id)
    if version.published_at is None:
        raise TicketCommandRejected(409, "WORKFLOW_NOT_PUBLISHED")
    template = version.content
    steps = [
        WorkflowStep.model_validate(
            task.model_dump(include=set(WorkflowStep.model_fields))
        )
        for task in plan.tasks
    ]

    def edges(items: list[PlanDependencyInput]) -> set[tuple[int, int]]:
        return {(edge.task_index, edge.predecessor_index) for edge in items}

    if steps != template.steps or edges(plan.dependencies) != edges(
        template.dependencies
    ):
        raise TicketCommandRejected(422, "WORKFLOW_PLAN_MISMATCH")


def task_workflow(db: Session, actor: Account, task_id: UUID) -> WorkflowExecutionView:
    task = db.scalar(task_query(db, actor).where(WorkTask.id == task_id))
    if task is None or (actor.role == "TECHNICIAN" and task.assignee_id != actor.id):
        raise TicketCommandRejected(404, "NOT_FOUND")
    plan = db.get(PlanVersion, task.plan_version_id)
    version = (
        db.get(WorkflowVersion, plan.workflow_version_id)
        if plan and plan.workflow_version_id
        else None
    )
    if version is None or version.published_at is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return WorkflowExecutionView(
        id=version.id,
        version=version.version,
        title=WorkflowDraft.model_validate(version.content).title,
    )
