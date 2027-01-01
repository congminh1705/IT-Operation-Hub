"""Summarize a bounded window of backend telemetry from standard input."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from math import ceil, isfinite
from typing import Any


def p95(samples: list[float]) -> float:
    return sorted(samples)[ceil(len(samples) * 0.95) - 1]


def summarize(lines: Iterable[str], limit_ms: float | None = None) -> dict[str, Any]:
    requests: dict[str, list[float]] = defaultdict(list)
    queries: dict[str, list[float]] = defaultdict(list)
    db_times: dict[str, list[float]] = defaultdict(list)
    errors: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    provider_times: list[float] = []
    input_tokens = output_tokens = unknown_usage = ignored = 0
    for line in lines:
        try:
            # Uvicorn may prepend a level to the JSON message.
            row = json.loads(line[line.index("{") :])
            if row["event"] == "http_request":
                path = row["route"]
                if not isinstance(path, str) or not path.startswith("/api/v1/"):
                    path = "unmatched"
                duration, db_ms, db_count = (
                    float(row[k]) for k in ("duration_ms", "db_ms", "db_queries")
                )
                if not all(isfinite(n) and n >= 0 for n in (duration, db_ms, db_count)):
                    raise ValueError
                failed = int(row["status"]) >= 500 or not row["completed"]
                requests[path].append(duration)
                db_times[path].append(db_ms)
                queries[path].append(db_count)
                errors[path] += int(failed)
            elif row["event"] == "provider_result":
                latency = float(row["latency_ms"])
                if not isfinite(latency) or latency < 0:
                    raise ValueError
                tokens = (row["input_tokens"], row["output_tokens"])
                status = str(row["status"])
                if all(type(t) is int and t >= 0 for t in tokens):
                    input_tokens += tokens[0]
                    output_tokens += tokens[1]
                else:
                    unknown_usage += 1
                outcomes[status] += 1
                provider_times.append(latency)
            elif row["event"] not in ("outbox_staged", "outbox_attempt"):
                ignored += 1
        except (ValueError, KeyError, TypeError, OverflowError):
            ignored += 1
    routes = {
        path: {
            "requests": len(samples),
            "errors": errors[path],
            "p95_ms": p95(samples),
            "db_p95_ms": p95(db_times[path]),
            "db_queries_p95": p95(queries[path]),
        }
        for path, samples in requests.items()
    }
    return {
        "routes": routes,
        "provider": {
            "outcomes": dict(outcomes),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "unknown_usage": unknown_usage,
            "p95_ms": p95(provider_times) if provider_times else None,
        },
        "ignored_lines": ignored,
        "alerts": [
            path
            for path, stats in routes.items()
            if stats["errors"] or (limit_ms is not None and stats["p95_ms"] > limit_ms)
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p95-ms", type=float)
    args = parser.parse_args()
    if args.p95_ms is not None and (not isfinite(args.p95_ms) or args.p95_ms <= 0):
        parser.error("Expected a positive finite latency threshold.")
    summary = summarize(sys.stdin, args.p95_ms)
    print(json.dumps(summary, sort_keys=True))
    if not summary["routes"] and not summary["provider"]["outcomes"]:
        return 2
    return int(bool(summary["alerts"]))


if __name__ == "__main__":
    raise SystemExit(main())
