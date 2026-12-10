"""Explicit single-runner migration command; never called by API/worker startup."""

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.util.exc import CommandError
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.infrastructure.database import create_database_engine

LOCK = "hashtext(current_database()), hashtext(current_schema())"


class MigrationBusy(RuntimeError):
    pass


def migrate_release(engine: Engine, artifact_sha: str) -> dict[str, str | None]:
    if not re.fullmatch(r"[0-9a-f]{40}", artifact_sha):
        raise ValueError("An exact artifact Git SHA is required")
    started = datetime.now(UTC).isoformat()
    with engine.connect() as connection:
        acquired = connection.scalar(text(f"SELECT pg_try_advisory_lock({LOCK})"))
        connection.commit()
        if not acquired:
            raise MigrationBusy("Another release migration owns this database/schema")
        try:
            before = MigrationContext.configure(connection).get_current_revision()
            connection.commit()
            checkout_config = Path(__file__).resolve().parents[1] / "alembic.ini"
            packaged_config = Path(__file__).resolve().parent / "_release/alembic.ini"
            config = Config(str(checkout_config if checkout_config.is_file() else packaged_config))
            with connection.begin():
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            after = MigrationContext.configure(connection).get_current_revision()
            return {"status": "committed", "before": before, "after": after,
                    "artifact_sha": artifact_sha, "started_at": started,
                    "ended_at": datetime.now(UTC).isoformat()}
        finally:
            connection.rollback()
            connection.execute(text(f"SELECT pg_advisory_unlock({LOCK})"))
            connection.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-sha", required=True)
    args = parser.parse_args()
    engine = create_database_engine(os.environ["ITOH_DATABASE_DSN"])
    try:
        print(json.dumps(migrate_release(engine, args.artifact_sha)))
    except MigrationBusy:
        parser.exit(2, "Migration blocked: another runner holds the release lock.\n")
    except (CommandError, SQLAlchemyError, ValueError, RuntimeError):
        # Never echo DSNs, SQL parameters or secrets. Do not retry/downgrade blindly.
        parser.exit(1, "Migration failed: keep traffic/workers stopped; inspect revision and transaction state before recovery.\n")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
