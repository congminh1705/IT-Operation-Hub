import asyncio
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any, Never
from uuid import UUID, uuid4

import pytest
from ai08_live import live_generator
from fastapi.testclient import TestClient
from psycopg.errors import SerializationFailure
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import QueuePool
from test_manual_work import TASKS, manual_input
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import TICKETS, create_ticket
from test_workflow_templates import URL, draft_body

from app.infrastructure.commands import CommandResult, IdempotencyConflict
from app.infrastructure.database import Database
from app.infrastructure.events import Actor, Target, enqueue_event
from app.infrastructure.models import AuditLog, DomainEvent, OutboxDelivery
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.automation import execution
from app.modules.automation.affected_work import affected_tasks
from app.modules.automation.candidate_ranking import (
    CandidateShortage,
    rank_and_assign,
    rank_assignment_candidates,
)
from app.modules.automation.execution import (
    AssignmentSnapshot,
    execute_assignment,
    prepare_assignment,
    revalidate_assignment,
)
from app.modules.automation.execution_delivery import (
    assignment_delivery_handler,
    run_assignment_delivery,
)
from app.modules.automation.policies import AutomationPolicy, PolicyEffect
from app.modules.automation.proposals import (
    ExceptionProposal,
    ExceptionSnapshot,
    Impact,
    VersionReference,
    store_exception_snapshot,
)
from app.modules.automation.provider import Proposal, ProviderInput, ProviderResult
from app.modules.automation.re_evaluation import affected_work_handler
from app.modules.organization.models import TeamMember
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import (
    PlanVersion,
    TaskAllocation,
    TaskDependency,
    WorkTask,
)
from app.modules.workforce.calendar import Interval
from app.modules.workforce.models import (
    CalendarDay,
    TaskSkillRequirement,
    WorkforceAbsence,
    WorkforceSkills,
)
from app.workers.delivery import claim_due, consume, record_failure


def test_exception_snapshot_persists_only_structured_current_evidence(
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    category, team = prepare_catalog(database)
    now = datetime(2026, 11, 25, 1, tzinfo=UTC)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    with (
        TestClient(app, base_url=ORIGIN) as client,
        TestClient(app, base_url=ORIGIN) as requester,
    ):
        admin_id, headers = actor(database, client, "ADMIN")
        _, requester_headers = actor(database, requester, "REQUESTER")
        ticket = create_ticket(
            requester, requester_headers, category, "Private requester content"
        )
        skill = command(
            client, "/api/v1/workforce/skills", headers, {"name": "Proposal skill"}
        ).json()["id"]
        plan_response = command(
            client, f"{TICKETS}/{ticket['id']}/plans", headers, manual_input(skill)
        )
        assert plan_response.status_code == 201, plan_response.text
        workflow_id = command(client, URL, headers, draft_body()).json()["id"]
        assert (
            command(
                client,
                f"{URL}/versions/{workflow_id}/publish",
                headers,
                {"expectedVersion": 1},
            ).status_code
            == 200
        )

    with database.transaction() as session:
        plan = session.scalars(select(PlanVersion)).one()
        task = session.scalars(select(WorkTask)).one()
        ticket_row = session.scalars(select(Ticket)).one()
        plan.workflow_version_id = UUID(workflow_id)
        plan.state = "Effective"
        task.assignment_locked = True
        policy = AutomationPolicy(
            id=uuid4(),
            workflow_version_id=UUID(workflow_id),
            grantor_id=admin_id,
            version=1,
            enabled=True,
            starts_at=now - timedelta(minutes=1),
            expires_at=now + timedelta(hours=1),
            scope={
                "team_ids": [team],
                "priorities": [ticket_row.priority],
                "actions": ["assign"],
                "assignment_limit": 1,
            },
        )
        session.add(policy)
        session.flush()
        session.add(WorkforceSkills(account_id=admin_id, version=1))
        session.flush()
        session.add(TeamMember(team_id=UUID(team), account_id=admin_id, active=True))
        session.execute(
            delete(TaskSkillRequirement).where(TaskSkillRequirement.task_id == task.id)
        )
        end = task.starts_at + timedelta(minutes=task.remaining_minutes)
        slot = Interval(starts_at=task.starts_at, ends_at=end)
        session.add(
            CalendarDay(
                account_id=admin_id,
                local_date=date(2026, 11, 25),
                workforce_version=1,
                holiday=False,
                budget_minutes=60,
                intervals=[slot.model_dump(mode="json")],
            )
        )
        snapshot = ExceptionSnapshot(
            ticket=VersionReference(id=ticket_row.id, version=ticket_row.version),
            plan=VersionReference(id=plan.id, version=plan.version),
            task=VersionReference(id=task.id, version=task.version),
            policy=VersionReference(id=policy.id, version=1),
            workforce=(VersionReference(id=admin_id, version=1),),
            sources=(VersionReference(id=task.id, version=task.version),),
            before=Impact(
                assignee_id=task.assignee_id,
                minutes=task.remaining_minutes,
                team_id=task.team_id,
            ),
            proposed=Impact(
                assignee_id=admin_id,
                minutes=task.remaining_minutes,
                team_id=task.team_id,
            ),
            proposed_slots=(slot,),
            reason="capacity",
            impact_summary="Capacity exception",
        )
        proposal = store_exception_snapshot(
            session, snapshot, now + timedelta(hours=2), clock=lambda: now
        )
        assert proposal.expires_at == policy.expires_at
        proposal_id = proposal.id
        expired = store_exception_snapshot(
            session,
            snapshot,
            now + timedelta(seconds=1),
            clock=lambda: now - timedelta(seconds=30),
        )
        expired.expires_at = now - timedelta(seconds=1)
        expired_id = expired.id
        stale = store_exception_snapshot(
            session, snapshot, now + timedelta(hours=1), clock=lambda: now
        )
        stale_id = stale.id
        rejected_id = store_exception_snapshot(
            session, snapshot, now + timedelta(hours=1), clock=lambda: now
        ).id
        infeasible_id = store_exception_snapshot(
            session,
            snapshot.model_copy(update={"proposed_slots": ()}),
            now + timedelta(hours=1),
            clock=lambda: now,
        ).id

    with database.transaction() as session:
        session.get_one(WorkTask, snapshot.task.id).assignment_locked = False
    prepared = prepare_assignment(
        database,
        actor_id=admin_id,
        task_id=snapshot.task.id,
        policy_id=snapshot.policy.id,
        candidate_id=admin_id,
        work_kind="general",
        clock=lambda: now,
    )
    assert prepared.slots == (slot,)
    pool = database.engine.pool
    assert isinstance(pool, QueuePool) and pool.checkedout() == 0
    with database.transaction() as session:
        assert revalidate_assignment(session, prepared, lambda: now).id == admin_id
        ticket_model = session.get_one(Ticket, snapshot.ticket.id)
        ticket_model.version += 1
        session.flush()
        with pytest.raises(TicketCommandRejected, match="STALE_EXECUTION_SNAPSHOT"):
            revalidate_assignment(session, prepared, lambda: now)
        ticket_model.version -= 1
        session.get_one(WorkTask, snapshot.task.id).assignment_locked = True

    with database.transaction() as session:
        temporary = session.begin_nested()
        source_task = session.get_one(WorkTask, snapshot.task.id)
        raw = {
            column.name: getattr(source_task, column.name)
            for column in WorkTask.__table__.columns
            if column.name != "id"
        }
        blocked = WorkTask(id=uuid4(), **{**raw, "status": "Blocked"})
        unrelated = WorkTask(id=uuid4(), **raw)
        session.add_all([blocked, unrelated])
        session.flush()
        session.add(
            TaskDependency(
                task_id=blocked.id,
                predecessor_id=source_task.id,
                plan_version_id=source_task.plan_version_id,
            )
        )
        event_id = enqueue_event(
            session,
            actor=Actor("user", admin_id),
            target=Target("work_task", source_task.id),
            event_type="task.progressed",
            schema_version=1,
            aggregate_version=source_task.version,
            handlers=("fixture.affected_work",),
            correlation_id=uuid4(),
            clock=lambda: now,
        )
        event = session.get_one(DomainEvent, event_id)
        selected = affected_tasks(session, event)
        assert {item.id for item in selected} == {source_task.id, blocked.id}
        assert (
            next(item.status for item in selected if item.id == blocked.id) == "Blocked"
        )
        source_task.version += 1
        session.flush()
        assert affected_tasks(session, event) == ()
        temporary.rollback()

    with database.session() as session:
        stored = session.get_one(ExceptionProposal, proposal_id)
        assert stored.snapshot == snapshot.model_dump(mode="json")
        assert "Private requester content" not in str(stored.snapshot)
        assert stored.decision_status == stored.execution_status == "Pending"

    with (
        TestClient(app, base_url=ORIGIN) as admin,
        TestClient(app, base_url=ORIGIN) as requester,
    ):
        _, headers = actor(database, admin, "ADMIN")
        actor(database, requester, "REQUESTER")
        operations = app.openapi()["paths"]
        assert operations["/api/v1/approvals"]["get"]["operationId"] == "listApprovals"
        assert (
            operations["/api/v1/approvals/{id}"]["get"]["operationId"] == "getApproval"
        )
        assert (
            operations["/api/v1/approvals/{id}/decisions"]["post"]["operationId"]
            == "decideApproval"
        )
        endpoint = f"/api/v1/approvals/{proposal_id}"
        assert requester.get(endpoint).status_code == 403
        assert len(admin.get("/api/v1/approvals").json()["items"]) == 5
        approval = admin.get(endpoint).json()
        body = {
            "expectedVersion": 1,
            "decision": "APPROVE",
            "reason": "Checked allocation feasibility",
            "snapshot_versions": approval["snapshot_versions"],
        }
        approved = command(admin, endpoint + "/decisions", headers, body)
        assert approved.status_code == 200, approved.text
        assert approved.json()["decision_status"] == "Approved"
        assert approved.json()["execution_status"] == "Pending"
        refused = command(
            admin,
            f"/api/v1/approvals/{infeasible_id}/decisions",
            headers,
            body,
        )
        assert (
            refused.status_code == 409
            and refused.json()["code"] == "APPROVAL_SUPERSEDED"
        )
        rejected = command(
            admin,
            f"/api/v1/approvals/{rejected_id}/decisions",
            headers,
            {**body, "decision": "REJECT"},
        )
        assert (
            rejected.status_code == 200
            and rejected.json()["decision_status"] == "Rejected"
        )
        expired_reply = command(
            admin, f"/api/v1/approvals/{expired_id}/decisions", headers, body
        )
        assert (
            expired_reply.status_code == 409 and expired_reply.json()["code"] == "APPROVAL_EXPIRED"
        )
        with database.transaction() as session:
            session.get_one(AutomationPolicy, snapshot.policy.id).enabled = False
            assert session.get_one(WorkTask, snapshot.task.id).assignee_id is None
        stale_reply = command(admin, f"/api/v1/approvals/{stale_id}/decisions", headers, body)
        assert (
            stale_reply.status_code == 409 and stale_reply.json()["code"] == "APPROVAL_SUPERSEDED"
        )

        with database.transaction() as session:
            session.get_one(AutomationPolicy, snapshot.policy.id).enabled = True
        assignment = f"{TASKS}/{snapshot.task.id}/assignment"
        data = {
            "expectedVersion": snapshot.task.version,
            "assignee_id": str(snapshot.proposed.assignee_id),
            "team_id": str(snapshot.proposed.team_id),
            "reason": "Execute reviewed assignment exception",
            "allocations": [slot.model_dump(mode="json")],
        }
        assert (
            command(admin, assignment, headers, data).json()["code"]
            == "ASSIGNMENT_UNAVAILABLE"
        )
        assert (
            command(
                admin,
                assignment,
                headers,
                {
                    **data,
                    "approval_id": str(proposal_id),
                    "expectedVersion": snapshot.task.version + 1,
                },
            ).json()["code"]
            == "ASSIGNMENT_APPROVAL_MISMATCH"
        )
        assert (
            command(
                admin, assignment, headers, {**data, "approval_id": str(proposal_id)}
            ).status_code
            == 200
        )
        assert (
            command(
                admin, assignment, headers, {**data, "approval_id": str(proposal_id)}
            ).json()["code"]
            == "ASSIGNMENT_APPROVAL_REQUIRED"
        )
        with database.session() as session:
            task = session.get_one(WorkTask, snapshot.task.id)
            assert task.assignment_locked
            assert task.assignee_id == snapshot.proposed.assignee_id
            assert (
                session.get_one(ExceptionProposal, proposal_id).execution_status
                == "Succeeded"
            )

        with database.transaction() as session:
            task = session.get_one(WorkTask, snapshot.task.id)
            task.assignment_locked = False
            version = task.version
        next_assignment = command(
            admin, assignment, headers, {**data, "expectedVersion": version}
        )
        assert next_assignment.status_code == 200, next_assignment.text
        endpoint = assignment + "-compensations"
        with database.transaction() as session:
            task = session.get_one(WorkTask, snapshot.task.id)
            audit = session.scalars(
                select(AuditLog).where(
                    AuditLog.target_id == task.id, AuditLog.action == "task.assigned"
                )
            ).one()
            compensation = {
                "expectedVersion": task.version,
                "assignment_audit_id": str(audit.id),
                "reason": "Restore the prior allocation",
            }
            task.status = "Done"
        denied = command(admin, endpoint, headers, compensation)
        assert (
            denied.status_code == 409
            and denied.json()["code"] == "COMPENSATION_UNAVAILABLE"
        )
        with database.transaction() as session:
            session.get_one(WorkTask, snapshot.task.id).status = "Ready"
        restored = command(admin, endpoint, headers, compensation)
        assert restored.status_code == 200, restored.text
        with database.session() as session:
            audit_rows = session.scalars(
                select(AuditLog).where(AuditLog.target_id == snapshot.task.id)
            ).all()
            history = {row.action: row for row in audit_rows}
            assert history["task.assignment_compensated"].before_after_redacted[
                "after"
            ]["compensated_audit_id"] == str(history["task.assigned"].id)
        assert command(admin, endpoint, headers, compensation).status_code == 409

    with (
        pytest.raises(TicketCommandRejected, match="STALE_APPROVAL_SNAPSHOT"),
        database.transaction() as session,
    ):
        task = session.scalars(select(WorkTask)).one()
        task.version += 1
        session.flush()
        store_exception_snapshot(
            session, snapshot, now + timedelta(hours=1), clock=lambda: now
        )

    with database.transaction() as session:
        task = session.get_one(WorkTask, snapshot.task.id)
        task.assignee_id = None
        for allocation in session.scalars(
            select(TaskAllocation).where(
                TaskAllocation.task_id == task.id, TaskAllocation.released_at.is_(None)
            )
        ):
            allocation.released_at = now
    executable = prepare_assignment(
        database,
        actor_id=admin_id,
        task_id=snapshot.task.id,
        policy_id=snapshot.policy.id,
        candidate_id=admin_id,
        work_kind="general",
        clock=lambda: now,
    )
    assert (
        run_assignment_delivery(
            database,
            uuid4(),
            executable.model_copy(update={"task_version": 999}),
            lambda: now,
        )["status"]
        == "stale"
    )
    assert (
        run_assignment_delivery(
            database,
            uuid4(),
            executable.model_copy(update={"candidate_id": uuid4()}),
            lambda: now,
        )["status"]
        == "infeasible"
    )
    with database.transaction() as session:
        session.get_one(AutomationPolicy, executable.policy_id).enabled = False
    assert (
        run_assignment_delivery(database, uuid4(), executable, lambda: now)["status"]
        == "denied"
    )
    with database.transaction() as session:
        session.get_one(AutomationPolicy, executable.policy_id).enabled = True

    async def rank(request: ProviderInput) -> ProviderResult:
        aliases = tuple(source.id for source in request.sources)
        assert admin_id not in aliases
        assert all(
            source.excerpt.startswith("Completion in minutes: ")
            for source in request.sources
        )
        return ProviderResult(
            "succeeded",
            "mock",
            1,
            output=Proposal(
                kind="proposal",
                summary="Available slots",
                source_ids=aliases,
                candidate_order=aliases,
            ),
        )

    async def forged(request: ProviderInput) -> ProviderResult:
        reply = await rank(request)
        assert isinstance(reply.output, Proposal)
        return ProviderResult(
            "succeeded",
            "mock",
            1,
            output=reply.output.model_copy(update={"candidate_order": (uuid4(),)}),
        )

    async def rank_for_task(
        generator: Callable[[ProviderInput], Awaitable[ProviderResult]],
    ) -> tuple[AssignmentSnapshot, ...] | CandidateShortage:
        return await rank_assignment_candidates(
            database,
            actor_id=admin_id,
            task_id=executable.task_id,
            policy_id=executable.policy_id,
            clock=lambda: now,
            generate=generator,
        )

    ranking = asyncio.run(rank_for_task(live_generator(database, lambda: now) or rank))
    assert isinstance(ranking, tuple) and executable in ranking
    with pytest.raises(TicketCommandRejected, match="INVALID_CANDIDATE_RANKING"):
        asyncio.run(rank_for_task(forged))

    shortage_intent = uuid4()
    with database.transaction() as session:
        membership = session.get_one(TeamMember, (executable.team_id, admin_id))
        membership.active = False

    async def should_not_rank(_: ProviderInput) -> ProviderResult:
        pytest.fail("No candidate should be sent to the model")

    for _ in range(2):
        shortage = asyncio.run(
            rank_and_assign(
                database,
                shortage_intent,
                actor_id=admin_id,
                task_id=executable.task_id,
                policy_id=executable.policy_id,
                clock=lambda: now,
                generate=should_not_rank,
            )
        )
        assert isinstance(shortage, CandidateShortage) and shortage.audit_id
    with database.transaction() as session:
        evidence = session.scalars(
            select(AuditLog).where(
                AuditLog.target_id == executable.task_id,
                AuditLog.action == "task.assignment_shortage",
            )
        ).one()
        assert evidence.before_after_redacted["after"]["reason_code"] == "CAPACITY"
        assert session.get_one(WorkTask, executable.task_id).assignee_id is None
        session.get_one(TeamMember, (executable.team_id, admin_id)).active = True

    intent = uuid4()

    def commit() -> CommandResult:
        return execute_assignment(database, intent, executable, lambda: now)

    from app.modules.work_management.allocation import assign_task
    real_assign = assign_task

    def fail_after_assignment(*args: Any, **kwargs: Any) -> Never:
        real_assign(*args, **kwargs)
        raise RuntimeError("Injected failure after domain write")

    with monkeypatch.context() as patch:
        patch.setattr(execution, "assign_task", fail_after_assignment)
        with pytest.raises(RuntimeError, match="Injected failure"):
            commit()
    with database.session() as session:
        assert session.get_one(WorkTask, executable.task_id).assignee_id is None
        assert session.get(PolicyEffect, (executable.policy_id, intent)) is None
        assert (
            session.scalar(
                select(DomainEvent).where(
                    DomainEvent.event_type == "task.assignment_automated"
                )
            )
            is None
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, replay = list(executor.map(lambda _: commit(), range(2)))
    assert first == replay
    assert first.version == executable.task_version + 1
    assert commit() == first
    with pytest.raises(IdempotencyConflict):
        execute_assignment(
            database,
            intent,
            executable.model_copy(
                update={"ticket_version": executable.ticket_version + 1}
            ),
            lambda: now,
        )
    with database.session() as session:
        event = session.scalars(
            select(DomainEvent).where(
                DomainEvent.event_type == "task.assignment_automated"
            )
        ).one()
        deliveries = list(session.scalars(
            select(OutboxDelivery).where(OutboxDelivery.event_id == event.id)
        ))
        assert {row.handler_purpose for row in deliveries} == {
            "work_management.affected_work", "task.assignment_notification",
        }
        assert len(deliveries) == 2
        assert session.scalars(
            select(AuditLog).where(AuditLog.action == "task.assignment_automated")
        ).one()
        assert (
            session.get_one(WorkTask, executable.task_id).assignee_id
            == executable.candidate_id
        )

    purpose = "fixture.automation_assignment"
    with database.transaction() as session:
        enqueue_event(
            session,
            actor=Actor("user", admin_id),
            target=Target("work_task", executable.task_id),
            event_type="fixture.assignment_delivery",
            schema_version=1,
            aggregate_version=first.version,
            handlers=(purpose,),
            correlation_id=uuid4(),
            clock=lambda: now,
        )
    claim = claim_due(database, (purpose,), now)[0]
    handler = assignment_delivery_handler(
        database, lambda session, event: (intent, executable), lambda: now
    )

    def temporarily_unavailable(*args: object, **kwargs: object) -> Never:
        raise OperationalError(None, None, SerializationFailure("synthetic"), False)

    with monkeypatch.context() as patch:
        # Before the command can read its saved result, a DB transaction may fail.
        import app.modules.automation.execution_delivery as delivery_module

        patch.setattr(delivery_module, "execute_assignment", temporarily_unavailable)
        with pytest.raises(OperationalError):
            consume(database, claim.delivery_id, claim.attempt, {purpose: handler}, now)
    record_failure(database, claim.delivery_id, claim.attempt, now, "consumer_failed")
    assert claim_due(database, (purpose,), now) == []
    later = now + timedelta(minutes=1)
    retry = claim_due(database, (purpose,), later)[0]
    assert retry.attempt == 2
    saved = consume(
        database, retry.delivery_id, retry.attempt, {purpose: handler}, later
    )
    assert saved == {
        "status": "succeeded",
        "task_id": str(first.id),
        "version": first.version,
    }
    with database.session() as session:
        assert session.scalars(
            select(AuditLog).where(AuditLog.action == "task.assignment_automated")
        ).one()
    with pytest.raises(IdempotencyConflict):
        execute_assignment(
            database,
            intent,
            executable.model_copy(update={"policy_version": 99}),
            lambda: now,
        )

    with database.transaction() as session:
        policy = session.get_one(AutomationPolicy, executable.policy_id)
        policy.scope = {
            **policy.scope,
            "actions": ["assign", "reassign", "deadline_reminder"],
            "assignment_limit": 5,
            "reminder_limit": 2,
            "reminder_recipient": "assignee",
            "reminder_interval_minutes": 30,
        }
        task = session.get_one(WorkTask, executable.task_id)
        task.assignment_locked = True
        task.status = "In Progress"
        ticket_model = session.get_one(Ticket, executable.ticket_id)
        sla_snapshot = ticket_model.sla_snapshot.copy()
        risk_ids = [
            enqueue_event(
                session,
                actor=Actor("user", admin_id),
                target=Target("ticket", ticket_model.id),
                event_type="ticket.sla_risk",
                schema_version=1,
                aggregate_version=ticket_model.version,
                handlers=("automation.affected_work",),
                correlation_id=uuid4(),
                clock=lambda: now,
            )
            for _ in range(2)
        ]
    proposal_intents: list[UUID] = []
    generate_live = live_generator(database, lambda: now)

    async def propose(intent: UUID, request: ProviderInput) -> ProviderResult:
        proposal_intents.append(intent)
        return await (generate_live or rank)(request)

    handle = affected_work_handler(database, lambda: now, generate=propose)
    with database.session() as session:
        assert handle(session, session.get_one(DomainEvent, risk_ids[0])) == {
            "selected": 1,
            "assigned": 0,
            "reminders": 1,
            "exceptions": 1,
        }
        assert handle(session, session.get_one(DomainEvent, risk_ids[1])) == {
            "selected": 1,
            "assigned": 0,
            "reminders": 0,
            "exceptions": 0,
        }
    with database.transaction() as session:
        task = session.get_one(WorkTask, executable.task_id)
        assert (
            task.assignee_id == admin_id
            and task.assignment_locked
            and task.status == "In Progress"
        )
        ticket_model = session.get_one(Ticket, executable.ticket_id)
        assert ticket_model.sla_snapshot == sla_snapshot
        ticket_model.version += 1
    with database.session() as session:
        assert (
            handle(session, session.get_one(DomainEvent, risk_ids[0]))["selected"] == 0
        )

    with TestClient(app, base_url=ORIGIN) as technician:
        candidate_id, _ = actor(database, technician, "TECHNICIAN")
    with database.transaction() as session:
        task = session.get_one(WorkTask, executable.task_id)
        task.status = "Ready"
        task.assignment_locked = False
        session.add(
            TeamMember(team_id=task.team_id, account_id=candidate_id, active=True)
        )
        session.add(WorkforceSkills(account_id=candidate_id, version=1))
        session.flush()
        session.add(
            CalendarDay(
                account_id=candidate_id,
                local_date=date(2026, 11, 25),
                workforce_version=1,
                holiday=False,
                budget_minutes=60,
                intervals=[slot.model_dump(mode="json")],
            )
        )
        profile = session.get_one(WorkforceSkills, admin_id)
        profile.version += 1
        session.add(
            WorkforceAbsence(
                id=uuid4(),
                account_id=admin_id,
                workforce_version=profile.version,
                starts_at=slot.starts_at,
                ends_at=slot.ends_at,
            )
        )
        event_id = enqueue_event(
            session,
            actor=Actor("user", admin_id),
            target=Target("workforce", admin_id),
            event_type="availability.changed",
            schema_version=1,
            aggregate_version=profile.version,
            handlers=("workforce.affected_work",),
            correlation_id=uuid4(),
            clock=lambda: now,
        )

    assert proposal_intents == []
    generate_guarded = live_generator(database, lambda: now) or rank

    async def revoke_during_proposal(_: UUID, request: ProviderInput) -> ProviderResult:
        with database.transaction() as session:
            session.get_one(AutomationPolicy, executable.policy_id).enabled = False
        response = await generate_guarded(request)
        assert response.status == "succeeded"
        return response

    guarded = affected_work_handler(
        database, lambda: now, generate=revoke_during_proposal
    )
    with database.session() as session:
        denied_effect = guarded(session, session.get_one(DomainEvent, event_id))
        assert denied_effect["assigned"] == 0
        assert session.get_one(WorkTask, executable.task_id).assignee_id == admin_id
        assert (
            session.get_one(Ticket, executable.ticket_id).sla_snapshot == sla_snapshot
        )
    with database.transaction() as session:
        session.get_one(AutomationPolicy, executable.policy_id).enabled = True
    with database.session() as session:
        result = handle(session, session.get_one(DomainEvent, event_id))
        assert result["assigned"] == 1
        assert session.get_one(WorkTask, executable.task_id).assignee_id == candidate_id
        assert handle(session, session.get_one(DomainEvent, event_id))["assigned"] == 0
        assert len(proposal_intents) == 1
        assignment_event = session.scalars(
            select(DomainEvent).where(
                DomainEvent.causation_id == event_id,
                DomainEvent.aggregate_id == executable.task_id,
            )
        ).first()
        assert assignment_event is not None

    # The same assignee can still be feasible in another slot after a partial absence.
    # Keeping the old invalid reservation would silently leave the task in conflict.
    with database.transaction() as session:
        partial_task = session.get_one(WorkTask, executable.task_id)
        previous_version = partial_task.version
        profile = session.get_one(WorkforceSkills, candidate_id)
        profile.version += 1
        session.add(CalendarDay(
            account_id=candidate_id, local_date=date(2026, 11, 25),
            workforce_version=profile.version, holiday=False, budget_minutes=60,
            intervals=[{"starts_at": slot.starts_at.isoformat(), "ends_at": partial_task.ends_at.isoformat()}],
        ))
        session.add(WorkforceAbsence(
            id=uuid4(), account_id=candidate_id, workforce_version=profile.version,
            starts_at=slot.starts_at, ends_at=slot.starts_at + timedelta(minutes=10),
        ))
        partial_event = enqueue_event(
            session, actor=Actor("user", admin_id), target=Target("workforce", candidate_id),
            event_type="availability.changed", schema_version=1, aggregate_version=profile.version,
            handlers=("workforce.affected_work",), correlation_id=uuid4(), clock=lambda: now,
        )
    with database.session() as session:
        assert handle(session, session.get_one(DomainEvent, partial_event))["assigned"] == 1
        adjusted = session.get_one(WorkTask, executable.task_id)
        assert adjusted.assignee_id == candidate_id and adjusted.version == previous_version + 1
        allocations = list(session.scalars(select(TaskAllocation).where(
            TaskAllocation.task_id == adjusted.id, TaskAllocation.released_at.is_(None),
        )))
        assert allocations and min(row.starts_at for row in allocations) >= slot.starts_at + timedelta(minutes=10)
        assert handle(session, session.get_one(DomainEvent, partial_event))["assigned"] == 0

    import os
    import time

    from celery import Celery
    from celery.contrib.testing.worker import start_worker

    from app.workers.runtime import app as runtime
    from app.workers.transport import Consumer, bind_delivery

    redis_url = os.getenv("ITOH_TEST_REDIS_URL")
    if redis_url:
        with database.transaction() as session:
            transport_ticket = session.get_one(Ticket, executable.ticket_id)
            transport_event = enqueue_event(
                session,
                actor=Actor("user", admin_id),
                target=Target("ticket", transport_ticket.id),
                event_type="ticket.priority_changed",
                schema_version=1,
                aggregate_version=transport_ticket.version,
                handlers=("automation.affected_work",),
                correlation_id=uuid4(),
                clock=lambda: now,
            )
        with Celery("wf09-test", broker=redis_url) as worker:
            worker.conf.update(
                task_queues=runtime.conf.task_queues,
                task_default_queue="sla",
                task_create_missing_queues=False,
                task_ignore_result=True,
                broker_transport_options={"global_keyprefix": f"wf09-{uuid4()}:"},
            )
            bind_delivery(
                worker,
                lambda: database,
                {"automation.affected_work": Consumer("sla", handle)},
            )
            with start_worker(worker, perform_ping_check=False, queues=["sla"]):
                worker.tasks["itoh.outbox.dispatch"]()
                for _ in range(80):
                    with database.session() as session:
                        delivery = session.scalars(
                            select(OutboxDelivery).where(
                                OutboxDelivery.event_id == transport_event
                            )
                        ).one()
                        if delivery.delivered_at is not None:
                            assert delivery.effect == {
                                "selected": 1,
                                "assigned": 0,
                                "reminders": 0,
                                "exceptions": 1,
                            }
                            break
                    time.sleep(0.1)
                else:
                    pytest.fail(
                        "Affected-work consumer did not complete the Redis delivery."
                    )
