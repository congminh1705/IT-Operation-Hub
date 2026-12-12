"""Run via stdin only in the disposable rehearsal container."""

import hashlib
import json
import os
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from test_attachment_api import FILE, PDF
from test_notification_delivery import (
    test_sla_current_recipient_checkpoint_and_unique_effect,
)
from test_organization import ORIGIN, SETTINGS, actor
from test_outbox_delivery import (
    test_leased_delivery_replays_committed_effect_and_preserves_newer_version,
)
from test_provider_budget import (
    test_provider_execution_settles_usage_and_preserves_timeout_and_cancel,
)
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database, create_database_engine
from app.infrastructure.models import OutboxDelivery
from app.main import create_app
from app.modules.attachments.storage import LocalStorage
from app.modules.auth.service import AuthService
from app.modules.automation.budget import (
    BudgetRejected,
    ProviderReservation,
    ReservationRequest,
    reserve,
)
from app.modules.notifications.service import deliver_sla
from app.workers.delivery import consume

mode = sys.argv[1]
for port in (443, 587):
    with socket.socket() as sock:
        sock.settimeout(2)
        assert sock.connect_ex(("192.0.2.1", port)) != 0
assert not os.path.exists("/proc/net/route") or not any(
    line.split()[1] == "00000000"
    for line in Path("/proc/net/route").read_text().splitlines()[1:]
)
print(mode, "no default route, HTTPS and SMTP denied")
if mode == "guard":
    sys.exit()
db = Database(create_database_engine(os.environ["ITOH_DATABASE_DSN"]))
root = Path("/tmp/files")
app = create_app(AuthService(db), SETTINGS, attachment_storage=LocalStorage(root))
state = Path("/tmp/state")
title = "QA05 restore"
if mode == "seed":
    test_sla_current_recipient_checkpoint_and_unique_effect(db, False)
    test_leased_delivery_replays_committed_effect_and_preserves_newer_version(db)
    test_provider_execution_settles_usage_and_preserves_timeout_and_cancel(db)
    with db.engine.connect() as conn:
        category = str(
            conn.exec_driver_sql("select id from ticket_category").scalar_one()
        )
    owner, other = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    _, headers = actor(db, owner, "REQUESTER")
    actor(db, other, "REQUESTER")
    ticket = create_ticket(owner, headers, category, title)
    path = "/api/v1/tickets/" + ticket["id"]
    upload = command(owner, path + "/attachments", headers, {"files": [FILE]})
    assert upload.status_code == 201
    download = "/api/v1/attachments/" + upload.json()["items"][0]["id"] + "/download"
    state.write_text(
        json.dumps(
            [
                dict(owner.cookies),
                dict(other.cookies),
                headers,
                category,
                path,
                download,
            ]
        )
    )
a, b, headers, category, path, download = json.loads(state.read_text())
owner, other = [TestClient(app, base_url=ORIGIN, cookies=c) for c in (a, b)]
assert owner.get(path).status_code == 200
assert owner.get(download).content == PDF
assert other.get(download).status_code == 404
print("owner 200, private bytes equal, unrelated requester 404")


def snapshot():
    observed = {}
    with db.engine.connect() as conn:
        assert (
            conn.exec_driver_sql("select version_num from alembic_version").scalar_one()
            == "0048_assignment_refusal"
        )
        assert conn.exec_driver_sql(
            "select bool_and(sla_snapshot is not null) from ticket"
        ).scalar_one()
        assert (
            conn.exec_driver_sql(
                "select count(*) from outbox_delivery where lease_until is not null and delivered_at is null"
            ).scalar_one()
            == 0
        )
        observed["completed"] = dict(
            conn.exec_driver_sql(
                "select id::text, md5(to_jsonb(t)::text) from outbox_delivery t where delivered_at is not null"
            ).all()
        )
        for table in (
            "ticket",
            "ticket_attachment",
            "sla_policy_revision",
            "notification",
            "outbox_delivery",
            "domain_event",
            "confirmed_command",
            "provider_reservation",
            "audit_log",
            "fixture_projection",
        ):
            rows = (
                conn.exec_driver_sql(
                    f"select to_jsonb(t)::text from {table} t order by 1"
                )
                .scalars()
                .all()
            )
            assert rows, table
            observed[table] = [
                len(rows),
                hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
            ]
    return observed


manifest = Path("/tmp/manifest")
if mode == "seed":
    manifest.write_text(json.dumps(snapshot()))
    print(manifest.read_text())
    sys.exit()
before = json.loads(manifest.read_text())
current = snapshot()
if mode == "final":
    assert before["completed"].items() <= current["completed"].items()
    for key in (
        "ticket",
        "ticket_attachment",
        "sla_policy_revision",
        "provider_reservation",
        "confirmed_command",
        "fixture_projection",
        "notification",
    ):
        assert before[key] == current[key], key
    with db.engine.connect() as conn:
        assert (
            conn.exec_driver_sql(
                "select count(*) from outbox_delivery where failure_code is not null or dead_at is not null"
            ).scalar_one()
            == 0
        )
        print(
            "final notifications",
            current["notification"][0],
            "completed",
            len(current["completed"]),
        )
    sys.exit()
assert before == current
if mode == "verify":
    assert path.endswith(create_ticket(owner, headers, category, title)["id"])
    now = datetime.now(UTC)
    deliver_sla(db, lambda: now)

    def fail(*args):
        raise AssertionError("replayed")

    with db.session() as s:
        deliveries = list(
            s.scalars(
                select(OutboxDelivery).where(OutboxDelivery.delivered_at.is_not(None))
            )
        )
        assert deliveries
        for row in deliveries:
            assert (
                consume(db, row.id, row.attempt, {row.handler_purpose: fail}, now)
                == row.effect
            )
        rows = list(s.scalars(select(ProviderReservation)))
        assert any(r.state == "settled" for r in rows) and any(
            r.state == "unknown" for r in rows
        )
        for r in rows:
            if r.attempt != 1:
                continue
            try:
                reserve(
                    db,
                    ReservationRequest(
                        r.window_id,
                        r.intent_id,
                        1,
                        r.mode,
                        r.operation,
                        r.model_id,
                        r.request_digest,
                        r.reserved_tokens,
                    ),
                    lambda: now,
                )
            except BudgetRejected as error:
                assert str(error) == "DUPLICATE_PROVIDER_ATTEMPT", error
            else:
                raise AssertionError("duplicate reservation")
    after = snapshot()
    for key in before:
        assert before[key] == after[key], key
    print(
        "command, notification, delivery and model retry dedup verified",
        len(deliveries),
        len(rows),
    )
