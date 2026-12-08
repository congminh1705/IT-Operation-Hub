from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from test_manual_work import TASKS, manual_input
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import TICKETS, create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.work_management.allocation import minutes
from app.modules.work_management.feasibility import (
    eligible_candidate,
    propose_allocation,
)
from app.modules.work_management.models import TaskAllocation, WorkTask


def patch(
    client: TestClient, headers: dict[str, str], url: str, body: Mapping[str, object]
) -> Response:
    return cast(
        Response,
        client.patch(
            url, json=dict(body), headers={**headers, "Idempotency-Key": str(uuid4())}
        ),
    )


def allocation(start: str, end: str) -> dict[str, str]:
    return {
        "starts_at": f"2026-11-25T{start}:00+07:00",
        "ends_at": f"2026-11-25T{end}:00+07:00",
    }


def test_manual_capacity_concurrency_and_progress_revalidation(
    database: Database,
) -> None:
    category, team = prepare_catalog(database)
    app = create_app(
        AuthService(
            database, clock=lambda: datetime.fromisoformat("2026-11-25T08:00:00+07:00")
        ),
        SETTINGS,
    )
    admin, manager, tech, requester = [
        TestClient(app, base_url=ORIGIN) for _ in range(4)
    ]
    _, admin_headers = actor(database, admin, "ADMIN")
    _, manager_headers = actor(database, manager, "IT_MANAGER")
    tech_id, tech_headers = actor(database, tech, "TECHNICIAN")
    _, owner_headers = actor(database, requester, "REQUESTER")
    ticket = create_ticket(requester, owner_headers, category, "Allocation test")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech_id, active=True))
    profile = f"/api/v1/workforce/{tech_id}"
    skill = command(
        admin, "/api/v1/workforce/skills", admin_headers, {"name": "Capacity skill"}
    ).json()["id"]
    calendar = {
        "local_date": "2026-11-25",
        "holiday": False,
        "budget_minutes": 30,
        "working_intervals": [allocation("08:00", "09:00")],
    }
    assert (
        patch(
            admin,
            admin_headers,
            profile,
            {
                "expectedVersion": 1,
                "reason": "Configured working schedule",
                "days": [calendar],
            },
        ).status_code
        == 200
    )
    plan = manual_input(skill)
    plan["tasks"] *= 2
    created = command(admin, f"{TICKETS}/{ticket['id']}/plans", admin_headers, plan)
    assert created.status_code == 201, created.text
    ids = [task["id"] for task in created.json()["tasks"]]
    request = {
        "expectedVersion": 1,
        "assignee_id": str(tech_id),
        "team_id": team,
        "reason": "Allocate approved working slot",
        "allocations": [allocation("08:00", "08:30")],
    }

    def assign(
        client: TestClient, headers: dict[str, str], task_id: str, **changes: object
    ) -> Response:
        return command(
            client, f"{TASKS}/{task_id}/assignment", headers, {**request, **changes}
        )

    assert assign(tech, tech_headers, ids[0]).status_code == 403
    assert (
        assign(admin, admin_headers, ids[0]).json()["code"] == "MISSING_VERIFIED_SKILLS"
    )
    assert (
        patch(
            admin,
            admin_headers,
            profile,
            {
                "expectedVersion": 2,
                "reason": "Verified independent evidence",
                "skills": [
                    {
                        "skill_id": skill,
                        "verified": True,
                        "evidence_ref": "review-record",
                        "evidence_version": 1,
                    }
                ],
            },
        ).status_code
        == 200
    )
    assert (
        assign(
            admin, admin_headers, ids[0], allocations=[allocation("08:00", "08:29")]
        ).json()["code"]
        == "INCOMPLETE_ALLOCATION"
    )
    assert (
        assign(admin, admin_headers, ids[0], expected_workforce_version=2).json()[
            "code"
        ]
        == "STALE_WORKFORCE_VERSION"
    )
    with database.session() as db:
        candidate = db.get(Account, tech_id)
        work = db.get(WorkTask, UUID(ids[0]))
        assert candidate and work
        now = work.starts_at
        assert not eligible_candidate(db, work, candidate, "account_creation", now)
        proposal = propose_allocation(db, work, candidate, "general", now)
        assert proposal.workforce_version == 3
        assert sum(map(minutes, proposal.allocations)) == work.remaining_minutes
    candidate_url = f"{TASKS}/{ids[0]}/allocation-candidates"
    candidates = admin.get(candidate_url, params={"action": "general"})
    assert candidates.status_code == 200, candidates.text
    assert candidates.json()["candidates"] == [proposal.model_dump(mode="json")]
    assert (
        admin.get(candidate_url, params={"action": "account_creation"}).json()[
            "candidates"
        ]
        == []
    )
    assert tech.get(candidate_url, params={"action": "general"}).status_code == 403
    request["expected_workforce_version"] = proposal.workforce_version
    # A candidate snapshot must not retain eligibility after current membership changes.
    with database.transaction() as db:
        membership = db.get(TeamMember, (UUID(team), tech_id))
        assert membership is not None
        membership.active = False
    assert assign(admin, admin_headers, ids[0]).json()["code"] == "INELIGIBLE_ASSIGNEE"
    assert tech.get(f"{TASKS}/{ids[0]}").status_code == 404
    assert admin.get(candidate_url, params={"action": "general"}).json()[
        "candidates"
    ] == []
    with database.transaction() as db:
        membership = db.get(TeamMember, (UUID(team), tech_id))
        assert membership is not None
        membership.active = True
    ready = Barrier(2, timeout=10)

    def compete(data: tuple[TestClient, dict[str, str], str]) -> Response:
        client, headers, task_id = data
        ready.wait()
        return assign(client, headers, task_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                compete,
                [(admin, admin_headers, ids[0]), (manager, manager_headers, ids[1])],
            )
        )
    assert sorted(result.status_code for result in results) == [200, 409]
    assert (
        next(result for result in results if result.status_code == 409).json()["code"]
        == "INSUFFICIENT_CAPACITY"
    )
    winner = next(
        result.json()["id"] for result in results if result.status_code == 200
    )
    loser = next(task_id for task_id in ids if task_id != winner)
    assert (
        assign(
            admin, admin_headers, loser, allocations=[allocation("08:30", "09:00")]
        ).json()["code"]
        == "INSUFFICIENT_CAPACITY"
    )
    lock = f"{TASKS}/{winner}/assignment-lock"
    assert (
        command(
            admin,
            lock,
            admin_headers,
            {
                "expectedVersion": 2,
                "locked": True,
                "reason": "Preserve reviewed assignment",
            },
        ).status_code
        == 200
    )
    assert (
        assign(admin, admin_headers, winner, expectedVersion=3).json()["code"]
        == "ASSIGNMENT_UNAVAILABLE"
    )
    with database.transaction() as db:
        row = db.get(WorkTask, UUID(winner))
        assert row is not None
        row.status = "Blocked"
    with database.session() as db:
        candidate = db.get(Account, tech_id)
        other = db.get(WorkTask, UUID(loser))
        blocked = db.get(WorkTask, UUID(winner))
        assert candidate and other and blocked
        with pytest.raises(TicketCommandRejected, match="INSUFFICIENT_CAPACITY"):
            propose_allocation(db, other, candidate, "general", other.starts_at)
        blocked.remaining_minutes += 1
        db.flush()
        with pytest.raises(TicketCommandRejected, match="UNALLOCATED_WORK"):
            propose_allocation(db, other, candidate, "general", other.starts_at)
    progress = f"{TASKS}/{winner}/progress"
    assert (
        command(
            tech,
            progress,
            tech_headers,
            {"expectedVersion": 3, "remaining_minutes": 25},
        ).status_code
        == 200
    )
    assert (
        command(
            tech,
            progress,
            tech_headers,
            {"expectedVersion": 4, "remaining_minutes": 30},
        ).json()["code"]
        == "ALLOCATION_REQUIRED"
    )
    assert (
        patch(
            admin,
            admin_headers,
            profile,
            {
                "expectedVersion": 3,
                "reason": "Change approved working schedule",
                "days": [
                    {**calendar, "working_intervals": [allocation("08:30", "09:00")]}
                ],
            },
        ).status_code
        == 200
    )
    assert (
        command(
            tech,
            progress,
            tech_headers,
            {
                "expectedVersion": 4,
                "remaining_minutes": 30,
                "allocations": [allocation("08:00", "08:30")],
            },
        ).json()["code"]
        == "SLOT_UNAVAILABLE"
    )
    increased = command(
        tech,
        progress,
        tech_headers,
        {
            "expectedVersion": 4,
            "remaining_minutes": 30,
            "allocations": [allocation("08:30", "09:00")],
        },
    )
    assert increased.status_code == 200, increased.text
    assert increased.json()["remaining_minutes"] == 30
    with database.session() as db:
        history = list(
            db.scalars(
                select(TaskAllocation).where(TaskAllocation.task_id == UUID(winner))
            )
        )
        assert (
            len(history) == 3
            and len([row for row in history if row.released_at is None]) == 1
        )


def test_multiday_preview_and_concurrent_calendar_edit(database: Database) -> None:
    from threading import Event

    from app.modules.workforce.availability import CalendarUpdate, update_calendar

    category, team = prepare_catalog(database)
    now = datetime.fromisoformat("2026-11-25T08:00:00+07:00")
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    admin, tech, requester = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    admin_id, headers = actor(database, admin, "ADMIN")
    tech_id, _ = actor(database, tech, "TECHNICIAN")
    _, owner_headers = actor(database, requester, "REQUESTER")
    ticket = create_ticket(requester, owner_headers, category, "Two-day capacity")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech_id, active=True))
    days = [
        {
            "local_date": day,
            "holiday": False,
            "budget_minutes": 30,
            "working_intervals": [
                {
                    "starts_at": f"{day}T08:00:00+07:00",
                    "ends_at": f"{day}T09:00:00+07:00",
                }
            ],
        }
        for day in ("2026-11-25", "2026-11-26")
    ]
    assert (
        patch(
            admin,
            headers,
            f"/api/v1/workforce/{tech_id}",
            {"expectedVersion": 1, "reason": "Verified two days", "days": days},
        ).status_code
        == 200
    )
    plan = manual_input("")
    plan["tasks"][0].update(
        required_skill_ids=[], ends_at="2026-11-26T09:00:00+07:00", estimated_minutes=60
    )
    created = command(admin, f"{TICKETS}/{ticket['id']}/plans", headers, plan)
    assert created.status_code == 201, created.text
    task_id = created.json()["tasks"][0]["id"]
    preview = admin.get(
        f"{TASKS}/{task_id}/allocation-candidates", params={"action": "general"}
    )
    assert preview.status_code == 200, preview.text
    candidate = preview.json()["candidates"][0]
    assert candidate["allocations"] == [
        {"starts_at": f"{day}T01:00:00Z", "ends_at": f"{day}T01:30:00Z"}
        for day in ("2026-11-25", "2026-11-26")
    ]
    request = {
        "expectedVersion": 1,
        "assignee_id": str(tech_id),
        "team_id": team,
        "reason": "Reviewed multi-day allocation",
        "allocations": candidate["allocations"],
        "expected_workforce_version": candidate["workforce_version"],
    }
    started = Event()

    def assign_after_edit() -> Response:
        with TestClient(app, base_url=ORIGIN) as client:
            client.cookies.update(admin.cookies)
            started.set()
            return command(client, f"{TASKS}/{task_id}/assignment", headers, request)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with database.transaction() as db:
            actor_row = db.get(Account, admin_id)
            assert actor_row
            update_calendar(
                db,
                actor_row,
                tech_id,
                CalendarUpdate.model_validate(
                    {
                        "expectedVersion": 2,
                        "reason": "Reduced approved availability",
                        "days": [{**days[1], "budget_minutes": 15}],
                    }
                ),
                lambda: now,
            )
            future = pool.submit(assign_after_edit)
            assert started.wait(5)
        result = future.result(timeout=10)
    assert (
        result.status_code == 409 and result.json()["code"] == "STALE_WORKFORCE_VERSION"
    )
    assert admin.get(f"{TASKS}/{task_id}").json()["allocations"] == []
    unavailable = admin.get(
        f"{TASKS}/{task_id}/allocation-candidates", params={"action": "general"}
    ).json()
    assert (
        unavailable["candidates"] == []
        and unavailable["infeasible"]["INSUFFICIENT_CAPACITY"] == 1
    )
