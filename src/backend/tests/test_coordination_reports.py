from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from test_manual_work import manual_input
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket
from test_workflow_templates import URL, draft_body

from app.infrastructure.database import Database
from app.infrastructure.events import Actor, SafeFacts, Target, enqueue_event
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.automation.action_outcomes import remember_assignment_refusal
from app.modules.automation.policies import AutomationPolicy, PolicyEffect
from app.modules.automation.proposals import (
    ExceptionProposal,
    ExceptionSnapshot,
    Impact,
    VersionReference,
)
from app.modules.organization.models import TeamMember
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import TaskAllocation, WorkTask
from app.modules.workforce.calendar import Interval
from app.modules.workforce.models import CalendarDay, WorkforceAbsence, WorkforceSkills

URL_REPORT = "/api/v1/reports/coordination"
NOW = datetime(2026, 12, 4, 5, tzinfo=UTC)
DAY = date(2026, 12, 4)


def test_coordination_reports_reconcile_current_and_committed_sources(
    database: Database,
) -> None:
    category, raw_team = prepare_catalog(database)
    team = UUID(raw_team)
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    admin, manager, tech, requester = [
        TestClient(app, base_url=ORIGIN) for _ in range(4)
    ]
    admin_id, ah = actor(database, admin, "ADMIN")
    manager_id, _ = actor(database, manager, "IT_MANAGER")
    tech_id, _ = actor(database, tech, "TECHNICIAN")
    _, rh = actor(database, requester, "REQUESTER")
    assert requester.get(URL_REPORT, params={"metric_id": "MET16"}).status_code == 403
    assert tech.get(URL_REPORT, params={"metric_id": "MET16"}).status_code == 403
    assert manager.get(URL_REPORT, params={"metric_id": "MET16"}).json()["total"] == 0
    public = create_ticket(requester, rh, category, "Coordination report fixture")
    tid = UUID(public["id"])
    with database.transaction() as db:
        db.get_one(Ticket, tid).created_at = NOW - timedelta(hours=3)
        for account in (tech_id, manager_id):
            db.add(TeamMember(team_id=team, account_id=account, active=True))

    body = manual_input("")
    task_input = {
        **body["tasks"][0],
        "required_skill_ids": [],
        "starts_at": "2026-12-04T08:00:00+07:00",
        "ends_at": "2026-12-04T10:00:00+07:00",
    }
    body["tasks"] = [task_input, {**task_input, "title": "Unallocated fixture"}]
    created = command(admin, f"/api/v1/tickets/{tid}/plans", ah, body)
    assert created.status_code == 201, created.text
    draft = created.json()
    activated = command(
        admin,
        f"/api/v1/plans/{draft['id']}/activate",
        ah,
        {
            "plan_version_id": draft["plan_version_id"],
            "expectedVersion": public["version"],
            "expected_effective_version_id": None,
        },
    )
    assert activated.status_code == 200, activated.text
    plan_id = UUID(draft["plan_version_id"])
    first, second = [UUID(row["id"]) for row in draft["tasks"]]
    template = command(admin, URL, ah, draft_body())
    assert template.status_code == 201, template.text
    workflow_id = UUID(template.json()["id"])
    policy_id, success_id, refusal_id, proposal_id = (uuid4() for _ in range(4))
    start = datetime(2026, 12, 4, 1, tzinfo=UTC)

    def ref(value: UUID) -> VersionReference:
        return VersionReference(id=value, version=1)

    with database.transaction() as db:
        task = db.get_one(WorkTask, first)
        task.assignee_id = tech_id
        task.status = "Blocked"
        db.add(WorkforceSkills(account_id=tech_id, version=1))
        db.flush()
        db.add(
            CalendarDay(
                account_id=tech_id,
                local_date=DAY,
                workforce_version=1,
                holiday=False,
                budget_minutes=90,
                intervals=[
                    Interval(
                        starts_at=start, ends_at=start + timedelta(hours=2)
                    ).model_dump(mode="json")
                ],
            )
        )
        for lower, upper in ((30, 70), (50, 80)):
            db.add(
                WorkforceAbsence(
                    id=uuid4(),
                    account_id=tech_id,
                    workforce_version=1,
                    starts_at=start + timedelta(minutes=lower),
                    ends_at=start + timedelta(minutes=upper),
                )
            )
        db.add(
            TaskAllocation(
                id=uuid4(),
                task_id=first,
                account_id=tech_id,
                local_date=DAY,
                starts_at=start,
                ends_at=start + timedelta(minutes=30),
                task_version=1,
            )
        )
        db.add(
            AutomationPolicy(
                id=policy_id,
                workflow_version_id=workflow_id,
                grantor_id=admin_id,
                version=1,
                enabled=False,
                starts_at=NOW - timedelta(hours=1),
                expires_at=NOW + timedelta(hours=1),
                scope={
                    "team_ids": [raw_team],
                    "priorities": ["P2"],
                    "actions": ["assign"],
                },
            )
        )
        db.flush()
        db.add(
            PolicyEffect(
                policy_id=policy_id,
                intent_id=success_id,
                allowance="assignment",
                task_id=first,
                committed_at=NOW,
            )
        )
        snapshot = ExceptionSnapshot(
            ticket=ref(tid),
            plan=ref(plan_id),
            task=ref(first),
            policy=ref(policy_id),
            workforce=(ref(tech_id),),
            sources=(ref(tid),),
            before=Impact(assignee_id=tech_id, minutes=30, team_id=team),
            proposed=Impact(assignee_id=tech_id, minutes=30, team_id=team),
            reason="capacity",
            impact_summary="Fixture capacity evidence",
        )
        db.add(
            ExceptionProposal(
                id=proposal_id,
                ticket_id=tid,
                snapshot=snapshot.model_dump(mode="json"),
                created_at=NOW - timedelta(hours=1),
                expires_at=NOW + timedelta(hours=1),
                version=1,
                decision_status="Rejected",
                execution_status="Pending",
            )
        )
        for item in (first, second):
            enqueue_event(
                db,
                actor=Actor("user", admin_id),
                target=Target("work_task", item),
                event_type="task.assigned",
                schema_version=1,
                aggregate_version=2,
                correlation_id=item,
                handlers=("fixture.assignment",),
                facts=SafeFacts(assignee_id=tech_id),
                clock=lambda: NOW,
            )
    for _ in range(2):
        remember_assignment_refusal(
            database, refusal_id, tid, second, team, "stale", NOW
        )
        remember_assignment_refusal(
            database, success_id, tid, first, team, "stale", NOW
        )
    separate = command(
        admin,
        f"/api/v1/tickets/{tid}/plans",
        ah,
        {
            **body,
            "expectedVersion": public["version"] + 1,
        },
    )
    # Keep draft existence independent of the effective workflow and its effects.
    assert separate.status_code == 201, separate.text

    def read(metric: str, **extra: str | int) -> dict[str, Any]:
        response = manager.get(
            URL_REPORT,
            params={
                "metric_id": metric,
                "from_date": DAY.isoformat(),
                "to_date": DAY.isoformat(),
                **extra,
            },
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert isinstance(payload, dict)
        return payload

    work = read("MET16", page_size=1)
    assert work["total"] == 2 and work["counts"] == {"Blocked": 1, "To Do": 1}
    risk = read("MET18")
    assert risk["total"] == 2
    assert next(item for item in risk["items"] if item["id"] == str(first))[
        "risk_reasons"
    ] == ["BLOCKED", "OVERDUE"]
    capacity = read("MET17")["capacity"]
    assert capacity == {
        "known_capacity_minutes": 70,
        "allocated_minutes": 30,
        "free_minutes": None,
        "unknown_days": 1,
        "unallocated_tasks": 1,
        "unallocated_minutes": 30,
    }
    approvals = read("MET19")["approvals"]
    assert approvals["drafts"] == 1 and approvals["current_pending"] == 0
    assert approvals["decisions"]["Rejected"] == 1 and approvals["executions"] == {}
    actions = read("MET20")
    assert actions["total"] == 2 and actions["counts"] == {"SUCCESS": 1, "CONFLICT": 1}
    assignment = read("MET21")
    assert assignment["assignments"] == {
        "samples": 1,
        "censored": 0,
        "median_seconds": 10800,
        "p95_seconds": 10800,
    }
    assert read("MET20", team_id=str(uuid4()))["total"] == 0
    # Exercise both report paths with real approval references and ensure
    # the number of SQL statements stays bounded across the batch.
    from sqlalchemy import event

    def measure(metric: str) -> tuple[int, int]:
        statements = []

        def capture(*args: object) -> None:
            statements.append(1)

        event.listen(database.engine, "before_cursor_execute", capture)
        try:
            total = read(metric)["total"]
            return int(total), len(statements)
        finally:
            event.remove(database.engine, "before_cursor_execute", capture)

    for count in (1, 99):
        with database.transaction() as db:
            for _ in range(count):
                key = uuid4()
                db.add(
                    ExceptionProposal(
                        id=uuid4(),
                        ticket_id=tid,
                        snapshot=snapshot.model_dump(mode="json"),
                        created_at=NOW,
                        expires_at=NOW + timedelta(hours=1),
                        version=1,
                        decision_status="Pending",
                        execution_status="Pending",
                    )
                )
                db.add(
                    ExceptionProposal(
                        id=key,
                        ticket_id=tid,
                        snapshot=snapshot.model_dump(mode="json"),
                        created_at=NOW,
                        expires_at=NOW + timedelta(hours=1),
                        version=1,
                        decision_status="Approved",
                        execution_status="Succeeded",
                    )
                )
                enqueue_event(
                    db,
                    actor=Actor("user", admin_id),
                    target=Target("work_task", first),
                    event_type="task.assignment_overridden",
                    schema_version=1,
                    aggregate_version=3,
                    correlation_id=key,
                    handlers=("fixture.assignment",),
                    facts=SafeFacts(approval_id=key),
                    clock=lambda: NOW,
                )
        measured = [measure(metric) for metric in ("MET19", "MET20")]
        if count == 1:
            baseline = measured
        else:
            assert measured == [
                (baseline[0][0] + 198, baseline[0][1]),
                (baseline[1][0] + 99, baseline[1][1]),
            ]
            assert read("MET19")["approvals"]["decisions"]["Superseded"] == 100
    with database.transaction() as db:
        db.get_one(TeamMember, (team, manager_id)).active = False
    assert read("MET16")["total"] == read("MET20")["total"] == 0
