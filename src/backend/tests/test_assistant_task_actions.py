from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from starlette.types import Message, Receive, Scope, Send
from test_assistant_ticket_actions import confirm_body, ticket_chat
from test_manual_allocation import allocation, patch
from test_manual_work import TASKS, manual_input
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import TICKETS, create_ticket

from app.infrastructure.database import Database
from app.infrastructure.models import DomainEvent
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember
from app.modules.tickets.models import Ticket
from app.modules.work_management.models import TaskDependency, WorkTask

ACTIONS = "/api/v1/assistant/task-actions"


@pytest.fixture
def work(database: Database) -> dict[str, Any]:
    return prepare_work(database)


def prepare_work(database:Database,day:str="2026-11-25", extra_capacity:bool=False)->dict[str,Any]:
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, tech, requester = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, ah = actor(database, admin, "ADMIN")
    tech_id, th = actor(database, tech, "TECHNICIAN")
    _, rh = actor(database, requester, "REQUESTER")
    ticket = create_ticket(requester, rh, category, "Specialist action card")
    tid = UUID(ticket["id"])
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech_id, active=True))
        db.get_one(Ticket, tid).assignee_id = tech_id

    slots = [{k:v.replace("2026-11-25",day) for k,v in allocation("08:00","08:30").items()}]
    response = patch(
        admin,
        ah,
        f"/api/v1/workforce/{tech_id}",
        {
            "expectedVersion": 1,
            "reason": "Verified working calendar",
            "days": [
                {
                    "local_date": day,
                    "holiday": False,
                    "budget_minutes": 60 if extra_capacity else 30,
                    "working_intervals": [{**slots[0],"ends_at":day+"T09:00:00+07:00"}] if extra_capacity else slots,
                }
            ],
        },
    )
    assert response.status_code == 200, response.text
    plan = manual_input("")
    work_task = {**plan["tasks"][0], "required_skill_ids": []}
    for field in ("starts_at","ends_at"):
        work_task[field]=work_task[field].replace("2026-11-25",day)
    plan["tasks"] = [
        {**work_task, "title": name} for name in ("Main task", "Prerequisite")
    ]
    response = command(admin, f"{TICKETS}/{tid}/plans", ah, plan)
    assert response.status_code == 201, response.text
    plan = response.json()
    response = command(
        admin,
        f"/api/v1/plans/{plan['id']}/activate",
        ah,
        {
            "plan_version_id": plan["plan_version_id"],
            "expectedVersion": ticket["version"],
            "expected_effective_version_id": None,
        },
    )
    assert response.status_code == 200, response.text
    ids = {row["title"]: row["id"] for row in plan["tasks"]}
    task_id = ids["Main task"]
    response = command(
        admin,
        f"{TASKS}/{task_id}/assignment",
        ah,
        {
            "expectedVersion": 1,
            "assignee_id": str(tech_id),
            "team_id": team,
            "reason": "Reserve approved execution window",
            "allocations": slots,
        },
    )
    assert response.status_code == 200, response.text
    chat = ticket_chat(tech, th, tid, "INTERNAL")
    requester_chat = ticket_chat(requester, rh, tid, "PUBLIC")

    def prepare(kind: str, version: int, **fields: object) -> Response:
        return command(
            tech,
            ACTIONS,
            th,
            {
                "conversation_id": chat,
                "task_id": task_id,
                "kind": kind,
                "task_version": version,
                **fields,
            },
        )

    def native_ready(version: int, **fields: object) -> Response:
        return command(
            tech,
            f"{TASKS}/{task_id}/transitions",
            th,
            {
                "expectedVersion": version,
                "target_status": "Ready",
                **fields,
            },
        )

    return {
        "app": app,
        "admin": admin,
        "ah": ah,
        "tech": tech,
        "th": th,
        "requester": requester,
        "rh": rh,
        "requester_chat": requester_chat,
        "chat": chat,
        "prepare": prepare,
        "ready": native_ready,
        "task_id": task_id,
        "tid": tid,
        "tech_id": tech_id,
        "predecessor": ids["Prerequisite"],
        "plan_version": plan["plan_version_id"],
    }


def test_specialist_cards_use_native_workflow(database: Database, work: dict[str, Any]) -> None:
    scoped = work["tech"].get(f"{TASKS}?ticket_id={work['tid']}")
    assert scoped.status_code == 200 and scoped.json()["total"] == 2
    assert work["tech"].get(f"{TASKS}?ticket_id=00000000-0000-0000-0000-000000000000").json()["total"] == 0
    assert work["requester"].get(f"{TASKS}?ticket_id={work['tid']}").status_code == 403
    assert work["tech"].get(f"/api/v1/assistant/conversations/{work['chat']}").json()["ticket_id"] == str(work["tid"])
    prepare, ready = work["prepare"], work["ready"]
    task_id, tech, th = work["task_id"], work["tech"], work["th"]
    refused = command(
        work["requester"],
        ACTIONS,
        work["rh"],
        {
            "conversation_id": work["requester_chat"],
            "task_id": task_id,
            "kind": "progress",
            "task_version": 2,
            "remaining_minutes": 0,
        },
    )
    assert refused.status_code == 403
    assert prepare("start", 2).json()["code"] == "INVALID_TASK_TRANSITION"
    assert ready(2).status_code == 200
    with database.transaction() as db:
        db.add(
            TaskDependency(
                task_id=UUID(task_id),
                predecessor_id=UUID(work["predecessor"]),
                plan_version_id=UUID(work["plan_version"]),
            )
        )
    assert prepare("start", 3).json()["code"] == "PREDECESSORS_INCOMPLETE"
    with database.transaction() as db:
        db.get_one(WorkTask, UUID(work["predecessor"])).status = "Done"

    def execute(kind: str, version: int, **fields: object) -> dict[str, Any]:
        made = prepare(kind, version, **fields)
        assert made.status_code == 201, made.text
        card = made.json()
        native_before = tech.get(f"{TASKS}/{task_id}").json()
        assert native_before["version"] == version
        response = command(
            tech, f"{ACTIONS}/{card['id']}/confirm", th, confirm_body(card)
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert isinstance(payload, dict)
        return payload

    assert execute("start", 3)["status"] == "In Progress"
    assert prepare("block", 4).json()["code"] == "REASON_REQUIRED"
    assert execute("progress", 4, remaining_minutes=10)["remaining_minutes"] == 10
    assert (
        execute("result", 5, result="Replaced failed cable")["remaining_minutes"] == 10
    )
    assert (
        prepare("done", 6, remaining_minutes=0).json()["code"]
        == "INCOMPLETE_TASK_RESULT"
    )
    assert (
        prepare("done", 6, result="Service restored").json()["code"]
        == "INCOMPLETE_TASK_RESULT"
    )
    assert execute("block", 6, reason="Awaiting validation")["status"] == "Blocked"
    assert ready(7, reason="Validation now available").status_code == 200
    assert execute("start", 8)["task_version"] == 9
    assert (
        execute("done", 9, remaining_minutes=0, result="Validated service")["status"]
        == "Done"
    )
    assert (
        work["requester"].get(f"{TICKETS}/{work['tid']}").json()["status"] != "Resolved"
    )


def test_outcome_replays_saved_effect_and_rechecks_assignment(database: Database, work: dict[str, Any]) -> None:
    prepare, ready = work["prepare"], work["ready"]
    task_id, tech, th = work["task_id"], work["tech"], work["th"]
    assert prepare("assign_colleague", 2).status_code == 422
    assert ready(2).status_code == 200
    made = prepare("start", 3)
    assert made.status_code == 201, made.text
    start = made.json()
    assert (
        command(
            tech, f"{ACTIONS}/{start['id']}/confirm", th, confirm_body(start)
        ).status_code
        == 200
    )

    made = prepare("progress", 4, remaining_minutes=25, result="Initial check")
    assert made.status_code == 201, made.text
    old = made.json()
    url = f"{ACTIONS}/{old['id']}"
    assert tech.get(url + "/outcome").status_code == 404
    edited = patch(
        tech,
        th,
        url,
        {
            "expectedVersion": old["version"],
            "task_version": 4,
            "remaining_minutes": 15,
            "result": "Confirmed cable issue",
        },
    )
    assert edited.status_code == 200, edited.text
    assert command(tech, url + "/confirm", th, confirm_body(old)).status_code == 409

    async def drop_reply(scope: Scope, receive: Receive, send: Send) -> None:
        async def discard(message: Message) -> None:
            if message["type"] == "http.response.start":
                assert message["status"] == 200
                raise TimeoutError("Fixture response dropped after commit")

        await work["app"](scope, receive, discard)

    key = {**th, "Idempotency-Key": "one-progress-effect"}
    latest = confirm_body(edited.json())
    lost = TestClient(drop_reply, base_url=ORIGIN, cookies=dict(tech.cookies))
    with pytest.raises(TimeoutError, match="response dropped"):
        lost.post(url + "/confirm", headers=key, json=latest)
    saved = tech.get(url + "/outcome")
    assert saved.status_code == 200, saved.text
    receipt = saved.json()
    assert receipt["task_id"] == task_id
    assert receipt["ticket_id"] == str(work["tid"])
    assert receipt["task_version"] == 5
    assert receipt["remaining_minutes"] == 15
    assert receipt["result"] == "Confirmed cable issue"
    assert tech.post(url + "/confirm", headers=key, json=latest).json() == receipt
    assert command(tech, url + "/confirm", th, latest).json() == receipt
    assert work["admin"].get(url + "/outcome").status_code == 404

    stale = prepare("result", 5, result="Keep this draft").json()
    updated = command(
        tech,
        f"{TASKS}/{task_id}/progress",
        th,
        {
            "expectedVersion": 5,
            "remaining_minutes": 10,
            "result": "Native update",
        },
    )
    assert updated.status_code == 200, updated.text
    stale_url = f"{ACTIONS}/{stale['id']}"
    assert (
        command(tech, stale_url + "/confirm", th, confirm_body(stale)).json()["code"]
        == "STALE_VERSION"
    )
    refreshed = patch(
        tech,
        th,
        stale_url,
        {
            "expectedVersion": stale["version"],
            "task_version": 6,
            "result": stale["result"],
        },
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["result"] == "Keep this draft"
    assert tech.get(url + "/outcome").json() == receipt

    with database.transaction() as db:
        task = db.get_one(WorkTask, UUID(task_id))
        task.assignee_id = None
        task.version += 1
    assert (
        command(
            tech, stale_url + "/confirm", th, confirm_body(refreshed.json())
        ).status_code
        == 403
    )
    assert tech.get(url + "/outcome").status_code == 403
    assert tech.post(url + "/confirm", headers=key, json=latest).status_code == 403
    with database.session() as db:
        task = db.get_one(WorkTask, UUID(task_id))
        assert task.version == 7
        assert task.result == "Native update"
        assert (
            db.scalar(
                select(func.count())
                .select_from(DomainEvent)
                .where(
                    DomainEvent.aggregate_id == task.id,
                    DomainEvent.event_type == "task.progressed",
                )
            )
            == 2
        )
