"""Native writes and SLA facts remain available with AI and broker unavailable."""

from typing import Any

import pytest
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from redis.retry import Retry
from test_assistant_task_actions import work
from test_ticket_reads import create_ticket

__all__ = ["work"]  # Re-export the native-task pytest fixture.


@pytest.fixture(autouse=True)
def unavailable_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ITOH_REDIS_URL", "redis://127.0.0.1:1/0")
    broker = Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2,
                   socket_timeout=0.2, retry=Retry(NoBackoff(), 0))
    try:
        with pytest.raises((RedisConnectionError, RedisTimeoutError)):
            broker.ping()
    finally:
        broker.close()


def test_native_core_with_ai_and_broker_unavailable(work: dict[str, Any]) -> None:
    requester, technician = work["requester"], work["tech"]
    path = f"/api/v1/tickets/{work['tid']}"
    before = requester.get(path).json()
    unavailable = requester.post(
        f"/api/v1/assistant/conversations/{work['requester_chat']}/messages",
        headers={**work["rh"], "Idempotency-Key": "qa02-unavailable"},
        json={"expectedVersion": 1, "content": "Synthetic provider outage check"},
    )
    assert unavailable.status_code == 503
    ready = work["ready"](2)
    assert ready.status_code == 200, ready.text
    saved = technician.get(f"/api/v1/tasks/{work['task_id']}")
    assert saved.status_code == 200 and saved.json()["status"] == "Ready"
    choices = requester.get("/api/v1/lookups?kind=ticket_categories")
    assert choices.status_code == 200
    created = create_ticket(requester, work["rh"], choices.json()["items"][0]["id"],
                            "QA02 core still available")
    assert created["id"]
    after = requester.get(path)
    assert after.status_code == 200
    for clock in ("response", "resolution"):
        assert after.json()["sla"][clock]["budget_seconds"] == before["sla"][clock]["budget_seconds"]
    assert requester.get("/api/v1/tickets").json()["total"] == 2
