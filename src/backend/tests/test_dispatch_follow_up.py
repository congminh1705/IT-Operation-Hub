from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.infrastructure.clock import utc_now
from app.infrastructure.database import Database
from app.infrastructure.events import Actor, Target, enqueue_event
from app.infrastructure.models import DomainEvent
from app.modules.auth.models import Account
from app.modules.automation.approvals import ApprovalDecision, decide, get_approval
from app.modules.automation.follow_up import REMINDER, REVIEW
from app.modules.automation.proposals import ExceptionProposal
from app.modules.automation.provider import ProviderInput, ProviderResult
from app.modules.automation.re_evaluation import affected_work_handler
from app.modules.notifications.service import Notification
from app.modules.work_management.models import WorkTask
from app.workers.registry import delivery_consumers
from local_runtime.dispatch_demo import _install, _reserve
from local_runtime.pilot import ROLES, local_id
from local_runtime.seed import prepare


def test_dispatch_follow_up(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ITOH_LOCAL_PASSWORD", uuid4().hex)
    for role in ROLES:
        monkeypatch.setenv(f"ITOH_LOCAL_{role}_EMAIL", f"{role.lower()}@demo")
    prepare(database)
    _install(database)
    handlers = delivery_consumers(database, utc_now)
    handle = handlers["automation.affected_work"].handler
    with database.session() as db:
        change = db.scalars(
            select(DomainEvent).where(DomainEvent.event_type == "load.changed")
        ).one()
        risk = db.scalars(
            select(DomainEvent).where(DomainEvent.event_type == "ticket.sla_risk")
        ).one()
        assert handle(db, risk)["reminders"] == 1
        assert handle(db, change)["assigned"] == 1
        assigned = db.scalars(
            select(DomainEvent).where(
                DomainEvent.event_type == "task.assignment_automated"
            )
        ).one()
        assert handle(db, assigned)["exceptions"] == 0

    with database.transaction() as db:
        remind = db.scalars(
            select(DomainEvent).where(
                DomainEvent.event_type == "automation.deadline_reminder_requested"
            )
        ).one()
        notify = handlers[REMINDER].handler
        assert notify(db, remind) == {"notifications": 1}
        assert notify(db, remind) == {"notifications": 0}
        note = db.scalars(select(Notification)).one()
        assert note.recipient_id == local_id("ADMIN") and note.kind == "sla"
        review = handlers[REVIEW].handler
        requests = db.scalars(
            select(DomainEvent).where(
                DomainEvent.event_type == "automation.exception_review_requested"
            )
        ).all()
        assert len(requests) == 3
        assert review(db, requests[0]) == {"status": "no_feasible_candidate"}
    _reserve(database)
    with database.transaction() as db:
        for event in db.scalars(
            select(DomainEvent).where(
                DomainEvent.event_type == "automation.exception_review_requested"
            )
        ):
            effect = review(db, event)
            assert "proposal_id" in effect
            db.flush()
            assert review(db, event) == effect
        rows = db.scalars(select(ExceptionProposal)).all()
        assert len(rows) == 2 and all(x.decision_status == "Pending" for x in rows)
        admin = db.get_one(Account, local_id("ADMIN"))
        approval = get_approval(db, admin, rows[0].id)
        decide(
            db,
            admin,
            approval.id,
            ApprovalDecision(
                expectedVersion=approval.version,
                decision="APPROVE",
                reason="Synthetic approval validation",
                snapshot_versions=approval.snapshot_versions,
            ),
            utc_now,
        )
        assert rows[0].decision_status == "Approved"
        trigger = enqueue_event(
            db,
            actor=Actor("user", local_id("ADMIN")),
            target=Target("team", local_id("team")),
            event_type="load.changed",
            schema_version=1,
            aggregate_version=1,
            handlers=("automation.affected_work",),
            correlation_id=uuid4(),
            clock=utc_now,
        )
    calls = []

    async def unavailable(intent: UUID, request: ProviderInput) -> ProviderResult:
        assert request.response_profile == "candidate_ranking"
        assert len(request.sources) == 2
        calls.append(intent)
        return ProviderResult("timeout", None, 0)

    fallback = affected_work_handler(
        database,
        utc_now,
        local_ranker=lambda task, people: unavailable if len(people) == 2 else None,
    )
    with database.session() as db:
        assert fallback(db, db.get_one(DomainEvent, trigger))["assigned"] == 1
        assert len(calls) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(WorkTask)
                .where(WorkTask.assignee_id.is_not(None))
            )
            == 2
        )
