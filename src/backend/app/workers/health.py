"""Local worker readiness and outbox lag without changing core API readiness."""

import json
import os
from datetime import UTC, datetime

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.infrastructure.database import Database, create_database_engine
from app.modules.sla.scanner import scan_freshness
from app.workers.delivery import delivery_metrics


def main() -> int:
    result: dict[str, bool | int | str | None] = {
        "broker_ready": False,
        "database_ready": False,
    }
    try:
        with Redis.from_url(
            os.environ.get("ITOH_REDIS_URL", "redis://127.0.0.1:6379/0"),
            socket_connect_timeout=2,
            socket_timeout=2,
        ) as broker:
            result["broker_ready"] = bool(broker.ping())
    except RedisError:
        pass
    dsn = os.environ.get("ITOH_DATABASE_DSN")
    if dsn:
        engine = create_database_engine(dsn)
        try:
            database, now = Database(engine), datetime.now(UTC)
            result.update(delivery_metrics(database, now))
            result.update(scan_freshness(database, now))
            result["database_ready"] = True
        except SQLAlchemyError:
            pass
        finally:
            engine.dispose()
    print(json.dumps(result))
    return int(not (result["broker_ready"] and result["database_ready"]))


if __name__ == "__main__":
    raise SystemExit(main())
