import json

from app.infrastructure.telemetry_summary import summarize


def test_summary_uses_nearest_rank_and_distinguishes_unknown_usage() -> None:
    path = "/api/v1/tickets/{id}"
    lines = [
        "INFO: "
        + json.dumps(
            {
                "event": "http_request",
                "route": path,
                "status": 200,
                "completed": True,
                "duration_ms": i,
                "db_queries": 2,
                "db_ms": 1,
                "request_id": "not-exported",
            }
        )
        for i in range(1, 21)
    ]
    lines.extend(
        [
            "invalid log line",
            json.dumps(
                {
                    "event": "provider_result",
                    "status": "timeout",
                    "latency_ms": 100,
                    "input_tokens": None,
                    "output_tokens": None,
                }
            ),
        ]
    )
    summary = summarize(lines, 18)
    assert summary["routes"][path]["p95_ms"] == 19
    assert summary["alerts"] == [path]
    assert summary["provider"]["unknown_usage"] == 1
    assert summary["ignored_lines"] == 1
    assert "not-exported" not in json.dumps(summary)
    assert not summarize(lines, 19)["alerts"]
