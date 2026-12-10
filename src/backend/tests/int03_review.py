"""Create isolated, synthetic PO review data through native INT-03 operations."""

import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
from int03_browser_worker import initial_assignment
from real_auth_browser import automation_evidence
from sqlalchemy import make_url
from sqlalchemy.schema import CreateSchema

from app.infrastructure.database import create_database_engine

ORIGIN = "http://127.0.0.1:3101"
API = "http://127.0.0.1:8101"


def guard() -> str:
    schema = os.environ["ITOH_REAL_E2E_SCHEMA"]
    assert re.fullmatch(r"int01_review_[a-z0-9_]+", schema)
    url = make_url(os.environ["ITOH_TEST_DATABASE_URL"])
    assert url.host == "127.0.0.1" and url.port == 55433
    return schema


def write(client: httpx.Client, path: str, body: dict[str, Any], method: str = "POST") -> dict[str, Any]:
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.request(
        method,
        "/api/v1" + path,
        json=body,
        headers={"X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
    )
    response.raise_for_status()
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def login(client: httpx.Client, role: str) -> None:
    client.cookies.clear()
    token = client.get("/api/v1/auth/csrf?purpose=login").json()["csrf_token"]
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": f"{role}@integration.invalid",
            "password": os.environ["ITOH_REAL_E2E_PASSWORD"],
        },
        headers={"X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
    )
    response.raise_for_status()


def seed() -> None:
    guard()
    with (
        httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=30) as admin,
        httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=30) as manager,
    ):
        login(admin, "admin")
        users = {
            person["role"]: person
            for person in admin.get("/api/v1/users?page_size=100").json()["items"]
            if person["email"].endswith("@integration.invalid")
        }
        team = admin.get("/api/v1/teams").json()["items"][0]
        for role in ("ADMIN", "IT_MANAGER"):
            current = admin.get(f"/api/v1/teams/{team['id']}").json()
            write(
                admin,
                f"/teams/{team['id']}/members",
                {
                    "user_id": users[role]["id"],
                    "expectedVersion": current["version"],
                    "active": True,
                    "reason": "Synthetic local PO review membership",
                },
            )
            if role == "ADMIN":
                login(admin, "admin")
        login(manager, "it_manager")
        skill = write(
            admin, "/workforce/skills", {"name": "INT03 — Kỹ năng mạng kiểm thử"}
        )
        day = (
            (datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")) + timedelta(days=1))
            .date()
            .isoformat()
        )
        for role in ("ADMIN", "TECHNICIAN"):
            account_id = users[role]["id"]
            path = f"/workforce/{account_id}"
            profile = admin.get("/api/v1" + path).json()
            write(
                admin,
                path,
                {
                    "expectedVersion": profile["version"],
                    "reason": "Synthetic local PO working calendar",
                    "days": [
                        {
                            "local_date": day,
                            "holiday": False,
                            "budget_minutes": 60,
                            "working_intervals": [
                                {
                                    "starts_at": f"{day}T09:00:00+07:00",
                                    "ends_at": f"{day}T10:00:00+07:00",
                                }
                            ],
                        }
                    ],
                },
                "PATCH",
            )
            profile = admin.get("/api/v1" + path).json()
            write(
                manager if role == "ADMIN" else admin,
                path,
                {
                    "expectedVersion": profile["version"],
                    "reason": "Synthetic independent skill verification",
                    "skills": [
                        {
                            "skill_id": skill["id"],
                            "verified": True,
                            "evidence_ref": "synthetic-po-review-evidence",
                            "evidence_version": 1,
                        }
                    ],
                },
                "PATCH",
            )
        category = admin.get("/api/v1/lookups?kind=ticket_categories").json()["items"][
            0
        ]
        result: dict[str, Any] = {"url": ORIGIN, "calendar_day": day, "fixtures": []}
        for index, (title, minutes) in enumerate(
            (("Kiểm tra kết nối mạng", 30), ("Đối chiếu phương án phân công", 20))
        ):
            workflow = write(
                admin,
                "/automation/workflows",
                {
                    "title": f"INT03 — {title}",
                    "steps": [
                        {
                            "title": title,
                            "estimated_minutes": minutes,
                            "effort_evidence_ref": "synthetic-reviewed-estimate",
                            "effort_evidence_version": 1,
                            "required_skill_ids": [skill["id"]],
                        }
                    ],
                },
            )
            write(
                admin,
                f"/automation/workflows/versions/{workflow['id']}/publish",
                {"expectedVersion": workflow["version"]},
            )
            now = datetime.now(UTC)
            policy = write(
                admin,
                "/automation/policies",
                {
                    "workflow_version_id": workflow["id"],
                    "starts_at": (now - timedelta(minutes=1)).isoformat(),
                    "expires_at": (now + timedelta(days=7)).isoformat(),
                    "team_ids": [team["id"]],
                    "priorities": ["P1", "P2", "P3", "P4"],
                    "actions": ["assign", "reassign", "deadline_reminder"]
                    if index == 0
                    else ["reassign", "deadline_reminder"],
                    "assignment_limit": 10,
                    "reminder_limit": 3,
                    "reminder_interval_minutes": 30,
                    "reminder_recipient": "assignee",
                },
            )
            write(
                admin,
                f"/automation/policies/{policy['id']}",
                {"expectedVersion": policy["version"], "enabled": True},
                "PATCH",
            )
            ticket = write(
                admin,
                "/tickets",
                {
                    "title": f"INT03 — {title}",
                    "description": "Dữ liệu giả lập phục vụ PO kiểm tra tích hợp INT-03.",
                    "category_id": category["id"],
                    "type": "INCIDENT",
                    "impact": "MEDIUM",
                    "urgency": "MEDIUM",
                },
            )
            plan = write(
                admin,
                f"/tickets/{ticket['id']}/plans",
                {
                    "expectedVersion": ticket["version"],
                    "workflow_version_id": workflow["id"],
                    "goal": title,
                    "tasks": [
                        {
                            **step,
                            "starts_at": f"{day}T09:00:00+07:00",
                            "ends_at": f"{day}T10:00:00+07:00",
                        }
                        for step in workflow["content"]["steps"]
                    ],
                },
            )
            write(
                admin,
                f"/plans/{plan['id']}/activate",
                {
                    "expectedVersion": ticket["version"],
                    "plan_version_id": plan["plan_version_id"],
                    "expected_effective_version_id": None,
                },
            )
            if index == 0:
                initial_assignment(
                    UUID(plan["tasks"][0]["id"]),
                    UUID(policy["id"]),
                    UUID(users["TECHNICIAN"]["id"]),
                )
                task = admin.get(f"/api/v1/tasks/{plan['tasks'][0]['id']}").json()
                write(
                    admin,
                    f"/tasks/{task['id']}/transitions",
                    {"expectedVersion": task["version"], "target_status": "Ready"},
                )
            else:
                automation_evidence(
                    UUID(ticket["id"]), UUID(policy["id"]), expires_hours=24
                )
            result["fixtures"].append(
                {
                    "ticket_id": ticket["id"],
                    "task_id": plan["tasks"][0]["id"],
                    "title": title,
                }
            )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    schema = guard()
    if sys.argv[1:] == ["schema"]:
        engine = create_database_engine(os.environ["ITOH_TEST_DATABASE_URL"])
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        engine.dispose()
    elif sys.argv[1:] == ["seed"]:
        seed()
    elif sys.argv[1:] == ["serve"]:
        import uvicorn
        from real_auth_browser import database

        from app.main import create_app
        from app.modules.auth.http import AuthSettings
        from app.modules.auth.service import AuthService

        uvicorn.run(
            create_app(
                AuthService(database()),
                AuthSettings(frozenset({ORIGIN}), secure_cookies=False),
            ),
            host="127.0.0.1",
            port=8101,
            log_level="warning",
        )
    else:
        raise SystemExit(
            "Use schema, seed or serve for the isolated local review environment"
        )
