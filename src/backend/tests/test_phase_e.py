import json
import logging
from datetime import UTC, datetime, timedelta
from itertools import permutations
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.automation.candidate_ranking import validate_ranking
from app.modules.automation.execution import AssignmentSnapshot
from app.modules.automation.provider import Proposal
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.workforce.calendar import Interval


def test_telemetry_excludes_request_values(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="uvicorn.error.itoh"):
        response = TestClient(create_app()).get(
            "/private-value?secret=private-value",
            headers={"X-Request-ID": "private-value"},
        )
    record = next(r.message for r in caplog.records if r.name == "uvicorn.error.itoh")
    assert "private-value" not in record
    data = json.loads(record)
    assert data["request_id"] == response.headers["x-request-id"]
    assert data["status"] == 404 and data["completed"] and data["duration_ms"] >= 0


def test_candidate_quality_matrix() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    ids = tuple(UUID(int=i) for i in range(1, 5))
    for minutes in [
        (1, 2, 3, 4),
        (4, 3, 2, 1),
        (1, 1, 2, 3),
        (2, 2, 2, 2),
        (3, 1, 4, 2),
    ]:
        snapshots = {
            key: AssignmentSnapshot.model_construct(
                slots=(Interval(starts_at=start, ends_at=start + timedelta(minutes=m)),)
            )
            for key, m in zip(ids, minutes, strict=True)
        }
        for order in permutations(ids):
            output = Proposal(
                kind="proposal",
                summary="Offline ranking",
                source_ids=ids,
                candidate_order=order,
            )
            if [minutes[ids.index(k)] for k in order] == sorted(minutes):
                assert validate_ranking(output, snapshots) == tuple(
                    snapshots[k] for k in order
                )
            else:
                with pytest.raises(
                    TicketCommandRejected, match="UNSUPPORTED_CANDIDATE_RANKING"
                ):
                    validate_ranking(output, snapshots)
    for evidence in (ids[:-1], ids + ids[:1], ids[:-1] + (UUID(int=99),)):
        with pytest.raises(TicketCommandRejected, match="INVALID_CANDIDATE_RANKING"):
            validate_ranking(
                Proposal(
                    kind="proposal",
                    summary="Invalid evidence",
                    source_ids=evidence,
                    candidate_order=ids,
                ),
                snapshots,
            )


def test_celery_warning_retains_telemetry() -> None:
    import subprocess
    import sys

    probe = """from app.workers.runtime import app
from app.infrastructure.observability import emit
import logging
app.log.setup_logging_subsystem(loglevel="WARNING")
emit("outbox_attempt",attempt=1)
logging.getLogger("unrelated").info("suppressed")
"""
    run = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, check=True, text=True
    )
    assert "outbox_attempt" in run.stderr and "suppressed" not in run.stderr
