"""Guarded, synthetic local review setup for INT-04; never a production seed."""

import json
import os
import re
import sys
from typing import Any
from uuid import UUID, uuid4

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
API = "http://127.0.0.1:8101"


def guard() -> str:
    schema = os.environ["ITOH_REAL_E2E_SCHEMA"]
    assert re.fullmatch(r"int01_review_int04_[a-z0-9_]+", schema)
    url = make_url(os.environ["ITOH_TEST_DATABASE_URL"])
    assert url.host == "127.0.0.1" and url.port == 55433
    return schema


def login(client: httpx.Client, role: str) -> None:
    token = client.get("/api/v1/auth/csrf?purpose=login").json()["csrf_token"]
    response = client.post(
        "/api/v1/auth/login",
        json={"email": f"{role}@integration.invalid", "password": os.environ["ITOH_REAL_E2E_PASSWORD"]},
        headers={"X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
    )
    response.raise_for_status()


def write(client: httpx.Client, path: str, body: dict[str, Any]) -> dict[str, Any]:
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/v1" + path, json=body,
        headers={"X-CSRF-Token": token, "Idempotency-Key": str(uuid4())},
    )
    response.raise_for_status()
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def seed() -> None:
    with httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=30) as admin:
        login(admin, "admin")
        users = {row["role"]: row for row in admin.get("/api/v1/users?page_size=100").json()["items"]}
        team = admin.get("/api/v1/teams").json()["items"][0]
        write(admin, f"/teams/{team['id']}/members", {
            "user_id": users["IT_MANAGER"]["id"], "expectedVersion": team["version"],
            "active": True, "reason": "Synthetic INT04 local inventory review",
        })
        fixtures = {}
        for code, state in [("INT04-LT-OWN", "In Stock"), ("INT04-LT-STOCK", "In Stock"), ("INT04-MONITOR-REPAIR", "Under Repair")]:
            row = write(admin, "/assets/planning-inventory", {
                "team_id": team["id"], "code": code, "serial": code + "-SERIAL",
                "asset_type": "MONITOR" if "MONITOR" in code else "LAPTOP",
                "state": state, "source_ref": "SYNTHETIC-INT04-PO-REVIEW", "source_version": 1,
                "purchase_date": "2026-01-01", "warranty_expiry": "2027-01-01",
            })
            fixtures[code] = row["id"]
        write(admin, f"/assets/{fixtures['INT04-LT-OWN']}/assignments", {
            "expected_version": 1, "user_id": users["REQUESTER"]["id"],
            "notes": "Synthetic local holder, not a real employee",
        })
    with httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=30) as requester:
        login(requester, "requester")
        category = requester.get("/api/v1/lookups?kind=ticket_categories").json()["items"][0]
        ticket = write(requester, "/tickets", {
            "title": "Kiểm tra thiết bị được cấp", "description": "Dữ liệu giả lập để PO kiểm tra tài sản và quyền xem ticket độc lập.",
            "category_id": category["id"], "type": "INCIDENT", "impact": "MEDIUM", "urgency": "MEDIUM",
            "asset_id": fixtures["INT04-LT-OWN"],
        })
        fixtures["ticket_id"] = ticket["id"]
    print(json.dumps({"schema": guard(), "fixtures": fixtures}, ensure_ascii=False))


if __name__ == "__main__":
    schema = guard()
    if sys.argv[1:] == ["schema"]:
        engine = create_database_engine(os.environ["ITOH_TEST_DATABASE_URL"])
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        engine.dispose()
    elif sys.argv[1:] == ["bootstrap"]:
        assert UUID(os.environ["ITOH_REAL_E2E_VERIFICATION"])
        os.environ["ITOH_REAL_E2E_TICKETS"] = "1"
        serve()
    elif sys.argv[1:] == ["serve"]:
        uvicorn.run(create_app(AuthService(database()), AuthSettings(frozenset({ORIGIN}), secure_cookies=False)), host="127.0.0.1", port=8101, log_level="warning")
    elif sys.argv[1:] == ["seed"]:
        seed()
    else:
        raise SystemExit("Use schema, bootstrap (once), serve (resume) or seed (once)")
