"""Scoped, typed entry point for coordination metrics."""

from collections import Counter
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import Account
from app.modules.organization.models import Team
from app.modules.organization.team_scope import effective_team_ids
from app.modules.reports.coordination_actions import (
    ActionFact,
    ApprovalFact,
    ApprovalSummary,
    AssignmentFact,
    AssignmentSummary,
    action_facts,
    approval_facts,
    assignment_facts,
)
from app.modules.reports.coordination_work import (
    CapacityFact,
    CapacitySummary,
    WorkFact,
    capacity_facts,
    work_facts,
)
from app.modules.reports.tickets import (
    ReportPeriodFilters,
    ReportWindow,
    report_window,
    require_management,
)


class CoordinationMetric(StrEnum):
    WORK = "MET16"
    CAPACITY = "MET17"
    RISK = "MET18"
    APPROVAL = "MET19"
    ACTION = "MET20"
    ASSIGNMENT = "MET21"


class CoordinationFilters(ReportPeriodFilters):
    metric_id: CoordinationMetric


type CoordinationItem = (
    WorkFact | CapacityFact | ApprovalFact | ActionFact | AssignmentFact
)


class CoordinationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime
    filters: CoordinationFilters
    window: ReportWindow | None
    total: int
    items: list[CoordinationItem]
    counts: dict[str, int]
    capacity: CapacitySummary | None = None
    approvals: ApprovalSummary | None = None
    assignments: AssignmentSummary | None = None


def coordination_scope(db: Session, actor: Account) -> frozenset[UUID]:
    require_management(actor)
    return (
        frozenset(db.scalars(select(Team.id).where(Team.active.is_(True))))
        if actor.role == "ADMIN"
        else effective_team_ids(db, actor.id)
    )


def coordination_report(
    db: Session,
    actor: Account,
    filters: CoordinationFilters,
    now: datetime,
) -> CoordinationReport:
    visible = coordination_scope(db, actor)
    teams = visible if filters.team_id is None else visible & {filters.team_id}
    metric = filters.metric_id
    window = (
        report_window(filters, now)
        if metric
        in {
            CoordinationMetric.CAPACITY,
            CoordinationMetric.ACTION,
            CoordinationMetric.ASSIGNMENT,
        }
        else None
    )
    report = CoordinationReport(
        as_of=now, filters=filters, window=window, total=0, items=[], counts={}
    )
    rows: list[CoordinationItem]
    if metric in {CoordinationMetric.WORK, CoordinationMetric.RISK}:
        facts = work_facts(db, teams, now)
        selected = (
            facts
            if metric == CoordinationMetric.WORK
            else [fact for fact in facts if fact.risk_reasons]
        )
        rows = list(selected)
        report.counts = dict(Counter(fact.status for fact in selected))
    elif metric == CoordinationMetric.CAPACITY:
        assert window is not None
        capacity, report.capacity = capacity_facts(db, teams, visible, window)
        rows = list(capacity)
    elif metric == CoordinationMetric.APPROVAL:
        approvals, report.approvals = approval_facts(db, visible, teams, now)
        rows = list(approvals)
    elif metric == CoordinationMetric.ACTION:
        assert window is not None
        actions = action_facts(db, visible, teams, window, now)
        rows = list(actions)
        report.counts = dict(Counter(action.outcome for action in actions))
    else:
        assert window is not None
        assignments, report.assignments = assignment_facts(db, teams, window, now)
        rows = list(assignments)

    report.total = len(rows)
    start = (filters.page - 1) * filters.page_size
    report.items = rows[start : start + filters.page_size]
    return report
