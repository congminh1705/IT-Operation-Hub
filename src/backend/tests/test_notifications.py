from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.notifications.service import (
    PURPOSES,
    Notification,
    consume_notification,
)
from app.modules.organization.models import TeamMember
from app.modules.tickets.models import Ticket
from app.workers.delivery import claim_due, consume

URL = "/api/v1/notifications"


def drain(database: Database, now: datetime) -> None:
    for claim in claim_due(database, PURPOSES, now, limit=500):
        handlers = dict.fromkeys(PURPOSES, consume_notification)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda _, claim=claim, handlers=handlers: consume(
                        database, claim.delivery_id, claim.attempt, handlers, now
                    ),
                    range(2),
                )
            )
        assert results[0] == results[1]


def test_recipient_rules_replay_and_revoked_projection(database: Database) -> None:
    category, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    requester, tech, manager, stranger = [
        TestClient(app, base_url=ORIGIN) for _ in range(4)
    ]
    requester_id, rh = actor(database, requester, "REQUESTER")
    tech_id, th = actor(database, tech, "TECHNICIAN")
    _, mh = actor(database, manager, "IT_MANAGER")
    actor(database, stranger, "REQUESTER")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech_id, active=True))
    ticket = create_ticket(requester, rh, category, "Secret ticket title")
    ticket_id = UUID(ticket["id"])
    base = f"/api/v1/tickets/{ticket_id}"
    assigned = manager.post(
        base + "/assignment",
        json={
            "team_id": team,
            "assignee_id": str(tech_id),
            "expectedVersion": 1,
            "reason": "Staffing change",
        },
        headers={**mh, "Idempotency-Key": str(uuid4())},
    )
    assert assigned.status_code == 200, assigned.text
    drain(database, datetime.now(UTC))
    assert requester.get(URL).json()["total"] == 0
    assert tech.get(URL).json()["total"] == 1
    for visibility in ("PUBLIC", "INTERNAL"):
        response = manager.post(
            base + "/comments",
            json={
                "content": "PRIVATE body must never be copied",
                "visibility": visibility,
            },
            headers={**mh, "Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 201, response.text
    drain(database, datetime.now(UTC))
    assert requester.get(URL).json()["total"] == 1
    inbox = tech.get(URL)
    assert inbox.headers["Cache-Control"] == "no-store"
    assert inbox.json()["total"] == inbox.json()["unread_count"] == 3
    assert "PRIVATE" not in inbox.text and "Secret ticket title" not in inbox.text
    assert manager.get(URL).json()["total"] == 0
    assert stranger.get(URL + "?recipient_id=" + str(tech_id)).json()["total"] == 0
    identifier = inbox.json()["items"][0]["id"]
    read_url = URL + f"/{identifier}/read"
    assert (
        requester.post(
            read_url, headers={**rh, "Idempotency-Key": "forged"}
        ).status_code
        == 404
    )
    assert tech.post(read_url, headers={"Idempotency-Key": "csrf"}).status_code == 403
    first = tech.post(read_url, headers={**th, "Idempotency-Key": "read"})
    assert first.status_code == 200, first.text
    assert first.json()["read_at"] is not None
    assert (
        tech.post(read_url, headers={**th, "Idempotency-Key": "read-again"}).json()[
            "read_at"
        ]
        == first.json()["read_at"]
    )
    assert tech.get(URL).json()["unread_count"] == 2
    unread = tech.get(URL, params={"unread_only": True, "page_size": 1}).json()
    assert unread["total"] == unread["unread_count"] == 2
    assert len(unread["items"]) == 1 and unread["items"][0]["read_at"] is None
    assert unread["items"][0]["id"] != identifier
    assert requester.get(URL).json()["unread_count"] == 1
    assert len(tech.get(URL + "?page_size=1").json()["items"]) == 1
    assert tech.get(URL + "?page=0").status_code == 422
    with database.transaction() as db:
        db.get_one(TeamMember, (UUID(team), tech_id)).active = False
    revoked = tech.get(URL).json()
    assert all(
        item["resource_reference"] is None and item["type"] == "unavailable"
        for item in revoked["items"]
    )
    replay = tech.post(read_url, headers={**th, "Idempotency-Key": "read"})
    assert replay.json()["resource_reference"] is None
    # New events after transfer cannot create effects for an out-of-scope recipient.
    response = manager.post(
        base + "/comments",
        json={"content": "Later note", "visibility": "INTERNAL"},
        headers={**mh, "Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 201
    drain(database, datetime.now(UTC))
    assert tech.get(URL).json()["total"] == 3
    with database.transaction() as db:
        db.get_one(Account, requester_id).active = False
    assert requester.get(URL).status_code == 401
    response = manager.post(
        base + "/comments",
        json={"content": "Later public", "visibility": "PUBLIC"},
        headers={**mh, "Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 201
    drain(database, datetime.now(UTC))
    with database.session() as db:
        assert (
            len(
                list(
                    db.scalars(
                        select(Notification).where(
                            Notification.recipient_id == requester_id
                        )
                    )
                )
            )
            == 1
        )
    assert TestClient(app, base_url=ORIGIN).get(URL).status_code == 401


def test_state_actor_exclusion_and_comment_delivery_through_redis(
    database: Database,
) -> None:
    import os
    from time import sleep

    import pytest
    from celery import Celery
    from celery.contrib.testing.worker import start_worker
    from kombu import Queue
    from test_ticket_lifecycle import command

    from app.workers.transport import Consumer, bind_delivery

    redis = os.getenv("ITOH_TEST_REDIS_URL")
    if not redis:
        pytest.skip("Set ITOH_TEST_REDIS_URL for real notification worker.")
    category, _ = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    requester, manager = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    _, rh = actor(database, requester, "REQUESTER")
    manager_id, mh = actor(database, manager, "IT_MANAGER")
    ticket = create_ticket(requester, rh, category, "Worker notification")
    base = f"/api/v1/tickets/{ticket['id']}"
    # Both actor and assignee: actor exclusion must win for public state events.
    with database.transaction() as db:
        db.get_one(Ticket, UUID(ticket["id"])).assignee_id = manager_id
    result = command(
        manager,
        base + "/transitions",
        mh,
        {"expectedVersion": 1, "target_status": "Open"},
    )
    assert result.status_code == 200, result.text
    result = command(
        requester,
        base + "/comments",
        rh,
        {"content": "A public reply", "visibility": "PUBLIC"},
    )
    assert result.status_code == 201, result.text
    claims = claim_due(database, PURPOSES, datetime.now(UTC))
    # Creation must be acknowledged even though it has no eligible recipient.
    assert len(claims) == 3
    with Celery("ops04-notifications", broker=redis) as worker:
        worker.conf.task_queues = (Queue("sla"),)
        worker.conf.broker_transport_options = {"global_keyprefix": f"ops04-{uuid4()}:"}
        bind_delivery(
            worker,
            lambda: database,
            {purpose: Consumer("sla", consume_notification) for purpose in PURPOSES},
        )
        with start_worker(worker, perform_ping_check=False, queues=["sla"]):
            for claim in claims:
                for _ in range(2):
                    worker.send_task(
                        "itoh.outbox.consume",
                        args=[str(claim.delivery_id), claim.attempt],
                        queue="sla",
                    )
            for _ in range(100):
                if (
                    requester.get(URL).json()["total"]
                    == manager.get(URL).json()["total"]
                    == 1
                ):
                    break
                sleep(0.1)
        assert requester.get(URL).json()["items"][0]["type"] == "state"
        assert manager.get(URL).json()["items"][0]["type"] == "comment"
        with database.session() as db:
            assert len(list(db.scalars(select(Notification)))) == 2
