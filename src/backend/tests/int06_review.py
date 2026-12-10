"""Local synthetic INT-06 review; uses native commands, never a production seed."""

import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import uvicorn
from real_auth_browser import database, serve
from sqlalchemy import make_url
from sqlalchemy.schema import CreateSchema

from app.infrastructure.database import create_database_engine
from app.main import create_app
from app.modules.auth.http import AuthSettings
from app.modules.auth.service import AuthService

ORIGIN = "http://127.0.0.1:3101"


def guard() -> str:
    schema = os.environ["ITOH_REAL_E2E_SCHEMA"]
    assert re.fullmatch(r"int01_review_int06_[a-z0-9_]+", schema)
    url = make_url(os.environ["ITOH_TEST_DATABASE_URL"])
    assert url.host == "127.0.0.1" and url.port == 55433
    return schema


def seed() -> None:
    def login(client: httpx.Client, role: str) -> None:
        token = client.get("/api/v1/auth/csrf?purpose=login").json()["csrf_token"]
        r = client.post(
            "/api/v1/auth/login",
            json={
                "email": role + "@integration.invalid",
                "password": os.environ["ITOH_REAL_E2E_PASSWORD"],
            },
            headers={"X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
        )
        r.raise_for_status()

    def command(client: httpx.Client, path: str, body: dict[str, Any], method: str = "POST") -> dict[str, Any]:
        token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        r = client.request(
            method,
            "/api/v1" + path,
            json=body,
            headers={"X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
        )
        r.raise_for_status()
        payload = r.json()
        assert isinstance(payload, dict)
        return payload

    with (
        httpx.Client(
            base_url="http://127.0.0.1:8101", headers={"Origin": ORIGIN}, timeout=30
        ) as requester,
        httpx.Client(
            base_url="http://127.0.0.1:8101", headers={"Origin": ORIGIN}, timeout=30
        ) as admin,
    ):
        login(requester, "requester")
        login(admin, "admin")
        people = {u["role"]: u for u in admin.get("/api/v1/users").json()["items"]}
        category = requester.get("/api/v1/lookups?kind=ticket_categories").json()[
            "items"
        ][0]
        tickets = []
        for title in (
            "INT06 - Waiting for synthetic user response",
            "INT06 - Unclaimed synthetic intake",
            "INT06 - Native work and capacity",
        ):
            existing = requester.get("/api/v1/tickets", params={"q": title}).json()[
                "items"
            ]
            match = next((item for item in existing if item["title"] == title), None)
            if match:
                tickets.append(admin.get("/api/v1/tickets/" + match["id"]).json())
                continue
            tickets.append(
                command(
                    requester,
                    "/tickets",
                    {
                        "title": title,
                        "description": "Synthetic local review only; no real employee data.",
                        "category_id": category["id"],
                        "type": "INCIDENT",
                        "impact": "MEDIUM",
                        "urgency": "MEDIUM",
                    },
                )
            )
        ticket = tickets[0]
        ticket = command(
            admin,
            f"/tickets/{ticket['id']}/assignment",
            {
                "expectedVersion": ticket["version"],
                "team_id": ticket["team_id"],
                "assignee_id": people["TECHNICIAN"]["id"],
                "reason": "Synthetic review current technician",
            },
        )
        for source, status in (
            ("New", "Open"),
            ("Open", "In Progress"),
            ("In Progress", "Pending"),
        ):
            if ticket["status"] != source:
                continue
            ticket = command(
                admin,
                f"/tickets/{ticket['id']}/transitions",
                {
                    "expectedVersion": ticket["version"],
                    "target_status": status,
                    "public_message": "Please provide the synthetic network checklist details."
                    if status == "Pending"
                    else None,
                    "reason": "Synthetic dashboard waiting state",
                },
            )
        work = tickets[2]
        local = datetime.now(ZoneInfo("Asia/Bangkok")) + timedelta(days=1)
        start = local.replace(hour=8, minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=1)
        staff_id = people["TECHNICIAN"]["id"]
        command(
            admin,
            f"/workforce/{staff_id}",
            {
                "expectedVersion": 1,
                "reason": "Synthetic verified working day",
                "days": [
                    {
                        "local_date": start.date().isoformat(),
                        "holiday": False,
                        "budget_minutes": 60,
                        "working_intervals": [
                            {"starts_at": start.isoformat(), "ends_at": end.isoformat()}
                        ],
                    }
                ],
            },
            "PATCH",
        )
        plan = command(
            admin,
            f"/tickets/{work['id']}/plans",
            {
                "expectedVersion": work["version"],
                "goal": "INT06 native reporting work evidence",
                "tasks": [
                    {
                        "title": "INT06 synthetic reviewed task",
                        "estimated_minutes": 30,
                        "starts_at": start.isoformat(),
                        "ends_at": end.isoformat(),
                        "effort_evidence_ref": "SYNTHETIC-INT06",
                        "effort_evidence_version": 1,
                        "required_skill_ids": [],
                    }
                ],
            },
        )
        command(
            admin,
            f"/plans/{plan['id']}/activate",
            {
                "expectedVersion": work["version"],
                "plan_version_id": plan["plan_version_id"],
                "expected_effective_version_id": None,
            },
        )
        task = plan["tasks"][0]
        command(
            admin,
            f"/tasks/{task['id']}/assignment",
            {
                "expectedVersion": 1,
                "team_id": work["team_id"],
                "assignee_id": staff_id,
                "reason": "Synthetic capacity reporting allocation",
                "allocations": [
                    {
                        "starts_at": start.isoformat(),
                        "ends_at": (start + timedelta(minutes=30)).isoformat(),
                    }
                ],
            },
        )
        teams = admin.get("/api/v1/teams").json()["items"]
        team = next(t for t in teams if t["id"] == work["team_id"])
        command(
            admin,
            f"/teams/{team['id']}/members",
            {
                "expectedVersion": team["version"],
                "user_id": people["IT_MANAGER"]["id"],
                "active": True,
                "reason": "Synthetic Manager coordination report scope",
            },
        )
    from test_notifications import drain

    drain(database(), datetime.now(UTC))
    print(
        json.dumps(
            {
                "schema": guard(),
                "ticket_ids": [x["id"] for x in tickets],
                "task_id": task["id"],
                "synthetic": True,
            }
        )
    )


if __name__ == "__main__":
    schema = guard()
    if sys.argv[1:] == ["schema"]:
        engine = create_database_engine(os.environ["ITOH_TEST_DATABASE_URL"])
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        engine.dispose()
    elif sys.argv[1:] == ["bootstrap"]:
        os.environ["ITOH_REAL_E2E_VERIFICATION"] = str(uuid4())
        os.environ["ITOH_REAL_E2E_TICKETS"] = "1"
        os.environ["ITOH_INT06_FIXTURE"] = "1"
        serve()
    elif sys.argv[1:] == ["serve"]:
        uvicorn.run(
            create_app(
                AuthService(database()),
                AuthSettings(frozenset({ORIGIN}), secure_cookies=False),
            ),
            host="127.0.0.1",
            port=8101,
            log_level="warning",
        )
    elif sys.argv[1:] == ["seed"]:
        seed()
    else:
        raise SystemExit(
            "Use schema, bootstrap once, seed once, or serve to resume. Synthetic local data only."
        )
