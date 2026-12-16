"""Opt-in local fixture. A real Celery worker consumes the synthetic load event."""

import argparse
import os
import secrets
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.clock import utc_now
from app.infrastructure.database import Database, create_database_engine
from app.infrastructure.events import Actor, Target, enqueue_event
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.automation import policies as pol
from app.modules.automation import workflows as wf
from app.modules.organization.models import Team, TeamMember
from app.modules.tickets.intake import TicketCreate
from app.modules.tickets.models import Ticket
from app.modules.tickets.service import create_text_ticket
from app.modules.work_management.models import PlanVersion, WorkTask
from app.modules.work_management.plans import PlanActivation, activate_plan
from app.modules.work_management.service import (
    ManualPlanCreate,
    ManualTaskInput,
    create_manual_plan,
)
from app.modules.workforce.calendar import Interval
from app.modules.workforce.models import (
    CalendarDay,
    Skill,
    UserSkill,
    WorkforceAbsence,
    WorkforceSkills,
)
from local_runtime.pilot import local_id


def main() -> None:
    engine = create_database_engine(os.environ["ITOH_DATABASE_DSN"])
    if engine.url.database != "itoh_local" or engine.url.host != "db":
        raise RuntimeError("Only for the local Compose fixture")
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--reserve",
        action="store_true",
        help="Add a backup technician after the initial demo has run.",
    )
    if parser.parse_args().reserve:
        add_reserve(Database(engine))
    else:
        _install(Database(engine))


def _install(database: Database) -> None:
    now = utc_now()
    start = (now + timedelta(days=1)).replace(hour=2, minute=0, second=0, microsecond=0)
    team_id = local_id("team")
    sid = local_id("dispatch-demo-v1")
    with database.transaction() as db:
        team = db.get_one(Team, team_id, with_for_update=True)
        if db.get(Skill, sid):
            print("Demo already installed")
            return
        admin = db.get_one(Account, local_id("ADMIN"))
        tech = db.get_one(Account, local_id("TECHNICIAN"))
        if (
            not db.get_one(TeamMember, (team_id, tech.id)).active
            or not tech.active
            or tech.role != "TECHNICIAN"
        ):
            raise RuntimeError("Missing demo technician")
        if db.get(WorkforceSkills, tech.id) or db.scalar(
            select(WorkTask.id).where(WorkTask.team_id == team_id).limit(1)
        ):
            raise RuntimeError("Existing workforce or team tasks, refusing to change")
        name = "DEMO · Hỗ trợ Wi-Fi"
        db.add(
            Skill(
                id=sid,
                name=name,
                name_key=name.casefold(),
                department_id=tech.department_id,
            )
        )
        db.add(WorkforceSkills(account_id=tech.id, version=1))
        db.flush()
        db.add(
            UserSkill(
                account_id=tech.id,
                skill_id=sid,
                version=1,
                verified=True,
                verified_by=admin.id,
                verified_at=now,
                verified_department_id=tech.department_id,
                evidence_ref="DEMO-WIFI-01",
                evidence_version=1,
                expires_at=now + timedelta(days=7),
            )
        )
        for offset, budget in enumerate([120, 15]):
            day = start + timedelta(days=offset)
            slot = Interval(starts_at=day, ends_at=day + timedelta(hours=2))
            db.add(
                CalendarDay(
                    account_id=tech.id,
                    local_date=day.date(),
                    workforce_version=1,
                    holiday=False,
                    budget_minutes=budget,
                    intervals=[slot.model_dump(mode="json")],
                )
            )
        db.add(
            WorkforceAbsence(
                id=uuid4(),
                account_id=tech.id,
                workforce_version=1,
                starts_at=start + timedelta(hours=1),
                ends_at=start + timedelta(hours=2),
            )
        )
        db.flush()
        workflow_id = create_workflow(db, admin, team, sid, name, now)
        for hours, case in [
            (0, "Đủ nguồn lực"),
            (1, "Kỹ thuật viên vắng mặt"),
            (24, "Chỉ còn 15 phút công suất"),
        ]:
            title = f"[DEMO] Wi-Fi · {case}"
            row = create_case(
                db, admin, team, workflow_id, title, start + timedelta(hours=hours)
            )
            if hours == 24:
                enqueue_event(
                    db,
                    actor=Actor("user", admin.id),
                    target=Target("ticket", row.id),
                    event_type="ticket.sla_risk",
                    schema_version=1,
                    aggregate_version=row.version,
                    handlers=("automation.affected_work",),
                    correlation_id=uuid4(),
                    clock=utc_now,
                )
        enqueue_event(
            db,
            actor=Actor("user", admin.id),
            target=Target("team", team.id),
            event_type="load.changed",
            schema_version=1,
            aggregate_version=team.version,
            handlers=("automation.affected_work",),
            correlation_id=uuid4(),
            clock=utc_now,
        )


def create_workflow(
    db: Session, admin: Account, team: Team, sid: UUID, name: str, now: datetime
) -> UUID:
    step = wf.WorkflowStep(
        title="DEMO · Kiểm tra kết nối Wi-Fi",
        estimated_minutes=30,
        effort_evidence_ref="DEMO-WIFI-01",
        effort_evidence_version=1,
        required_skill_ids=[sid],
    )
    workflow = wf.create_draft(
        db, admin, wf.WorkflowDraft(title=name, steps=[step]), utc_now
    )
    db.flush()
    wf.publish_version(
        db, admin, workflow.id, wf.WorkflowPublish(expectedVersion=1), utc_now
    )
    db.flush()
    policy = pol.create_policy(
        db,
        admin,
        pol.PolicyCreate(
            team_ids=[team.id],
            priorities=["P3"],
            workflow_version_id=workflow.id,
            starts_at=now,
            expires_at=now + timedelta(days=3),
            actions=["assign", "deadline_reminder"],
            assignment_limit=1,
            reminder_limit=1,
            reminder_interval_minutes=60,
            reminder_recipient="manager",
        ),
        utc_now,
    )
    db.flush()
    pol.set_policy_state(
        db,
        admin,
        policy.id,
        pol.PolicyState(expectedVersion=1, enabled=True),
        utc_now,
    )
    db.flush()
    return workflow.id


def create_case(
    db: Session, admin: Account, team: Team, workflow_id: UUID, title: str, at: datetime
) -> Ticket:
    step = wf.get_version(db, admin, workflow_id).content.steps[0]
    ticket = create_text_ticket(
        db,
        Actor("user", local_id("REQUESTER")),
        TicketCreate(
            title=title,
            description="Tình huống điều phối giả lập. " + title,
            type="INCIDENT",
            category_id=local_id("network"),
            impact="MEDIUM",
            urgency="MEDIUM",
        ),
        utc_now,
    )
    db.flush()
    row = db.get_one(Ticket, ticket.id)
    if row.team_id != team.id or row.priority != "P3":
        raise RuntimeError("Unexpected intake configuration")
    task = ManualTaskInput(
        **step.model_dump(), starts_at=at, ends_at=at + timedelta(hours=1)
    )
    plan = create_manual_plan(
        db,
        admin,
        row.id,
        ManualPlanCreate(
            goal=title,
            expectedVersion=1,
            workflow_version_id=workflow_id,
            tasks=[task],
        ),
        utc_now,
    )
    db.flush()
    version = db.get_one(PlanVersion, plan.id)
    activate_plan(
        db,
        admin,
        version.plan_id,
        PlanActivation(
            plan_version_id=version.id,
            expectedVersion=1,
            expected_effective_version_id=None,
        ),
        utc_now,
    )
    db.flush()
    print(row.code, title)
    return row


def add_reserve(database: Database) -> None:
    """Add a non-interactive reserve technician only to this synthetic exercise."""
    if database.engine.url.database != "itoh_local" or database.engine.url.host != "db":
        raise RuntimeError("Local Compose only")
    _reserve(database)


def _reserve(database: Database) -> None:
    with database.transaction() as db:
        team = db.get_one(Team, local_id("team"), with_for_update=True)
        if db.get(Account, local_id("dispatch-backup")):
            return
        tech = db.get_one(Account, local_id("TECHNICIAN"))
        admin = db.get_one(Account, local_id("ADMIN"))
        sid = local_id("dispatch-demo-v1")
        db.get_one(Skill, sid)
        now = utc_now()
        start = db.scalar(
            select(WorkTask.starts_at)
            .where(
                WorkTask.team_id == team.id,
                WorkTask.effort_evidence_ref == "DEMO-WIFI-01",
            )
            .order_by(WorkTask.starts_at)
        )
        if start is None or start <= now:
            raise RuntimeError("Expected future demo calendar")
        backup = Account(
            id=local_id("dispatch-backup"),
            email="dispatch-backup@demo",
            display_name="DEMO · Kỹ thuật viên dự phòng",
            active=True,
            role="TECHNICIAN",
            version=1,
            department_id=tech.department_id,
            password_hash=AuthService(database).hasher.hash(secrets.token_urlsafe(40)),
        )
        db.add(backup)
        db.flush()
        db.add(WorkforceSkills(account_id=backup.id, version=1))
        db.add(TeamMember(team_id=team.id, account_id=backup.id, active=True))
        rank_skill = local_id("dispatch-ranking-skill")
        name = "DEMO · Xếp hạng nhân sự"
        db.add(
            Skill(
                id=rank_skill,
                name=name,
                name_key=name.casefold(),
                department_id=tech.department_id,
            )
        )
        db.flush()
        for person, skill in [(backup, sid), (backup, rank_skill), (tech, rank_skill)]:
            db.add(
                UserSkill(
                    account_id=person.id,
                    skill_id=skill,
                    version=1,
                    verified=True,
                    verified_by=admin.id,
                    verified_at=now,
                    verified_department_id=person.department_id,
                    evidence_ref="DEMO-WIFI-02",
                    evidence_version=1,
                    expires_at=now + timedelta(days=7),
                )
            )
        for offset in (0, 1):
            day = start + timedelta(days=offset)
            slot = Interval(
                starts_at=day + timedelta(minutes=10), ends_at=day + timedelta(hours=2)
            )
            db.add(
                CalendarDay(
                    account_id=backup.id,
                    local_date=day.date(),
                    workforce_version=1,
                    holiday=False,
                    budget_minutes=110,
                    intervals=[slot.model_dump(mode="json")],
                )
            )
        db.flush()
        workflow_id = create_workflow(db, admin, team, rank_skill, name, now)
        create_case(
            db,
            admin,
            team,
            workflow_id,
            "[DEMO] Wi-Fi · Xếp hạng hai kỹ thuật viên",
            start,
        )


if __name__ == "__main__":
    main()
