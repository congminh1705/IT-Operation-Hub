import json
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.attachments.service import Attachment, reconcile, reserve
from app.modules.attachments.storage import LocalStorage
from app.modules.auth.service import AuthService
from app.modules.organization.models import TeamMember
from app.modules.tickets.models import Ticket

PDF = b"%PDF-1.7\n%%EOF"
FILE = {
    "filename": "report.pdf",
    "media_type": "application/pdf",
    "content_base64": b64encode(PDF).decode(),
}


def test_attachment_audience_and_replay(database: Database, tmp_path: Path) -> None:
    category, team = prepare_catalog(database)
    store = LocalStorage(tmp_path)
    app = create_app(AuthService(database), SETTINGS, attachment_storage=store)
    requester, technician = (TestClient(app, base_url=ORIGIN) for _ in range(2))
    _, owner_headers = actor(database, requester, "REQUESTER")
    tech, staff_headers = actor(database, technician, "TECHNICIAN")
    with database.transaction() as db:
        db.add(TeamMember(team_id=UUID(team), account_id=tech, active=True))
    ticket = create_ticket(
        requester, owner_headers, category, "Private attachment ticket"
    )
    base = f"/api/v1/tickets/{ticket['id']}"
    url = base + "/attachments"
    mixed = requester.post(
        url,
        headers={**owner_headers, "Idempotency-Key": "mixed"},
        json={"files": [FILE, {**FILE, "filename": "payload.svg"}]},
    )
    assert mixed.status_code == 422
    assert not list(tmp_path.iterdir())

    first = requester.post(
        url,
        headers={**owner_headers, "Idempotency-Key": "public"},
        json={"files": [FILE]},
    )
    assert first.status_code == 201, first.text
    replay = requester.post(
        url,
        headers={**owner_headers, "Idempotency-Key": "public"},
        json={"files": [FILE]},
    )
    assert replay.json() == first.json()

    comment = technician.post(
        base + "/comments",
        headers={**staff_headers, "Idempotency-Key": "note"},
        json={"content": "Internal evidence", "visibility": "INTERNAL"},
    )
    assert comment.status_code == 201, comment.text
    note_url = url + "?comment_id=" + comment.json()["id"]
    internal = technician.post(
        note_url,
        headers={**staff_headers, "Idempotency-Key": "internal"},
        json={"files": [FILE]},
    )
    assert internal.status_code == 201, internal.text
    download = "/api/v1/attachments/" + internal.json()["items"][0]["id"] + "/download"
    assert requester.get(note_url).status_code == 404
    assert requester.get(download).status_code == 404
    response = technician.get(download)
    assert response.content == PDF
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["cache-control"] == "no-store"
    assert len(list(tmp_path.iterdir())) == 2
    with database.transaction() as db:
        db.get_one(TeamMember, (UUID(team), tech)).active = False
    assert technician.get(download).status_code == 404

    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == 1
        assert db.scalar(select(func.count()).select_from(Attachment)) == 2


def test_failed_batch_and_orphan_recovery(database: Database, tmp_path: Path) -> None:
    class FaultStorage(LocalStorage):
        def put(self, key: UUID, content: bytes, media_type: str) -> None:
            fail = any(self.root.iterdir())
            super().put(key, content, media_type)
            if fail:
                raise OSError("interrupted object write")

    category, _ = prepare_catalog(database)
    bad_app = create_app(
        AuthService(database), SETTINGS, attachment_storage=FaultStorage(tmp_path)
    )
    requester = TestClient(bad_app, base_url=ORIGIN)
    _, headers = actor(database, requester, "REQUESTER")
    ticket = create_ticket(requester, headers, category, "Retry attachment ticket")
    url = f"/api/v1/tickets/{ticket['id']}/attachments"
    command = {**headers, "Idempotency-Key": "retry"}
    failed = requester.post(url, headers=command, json={"files": [FILE, FILE]})
    assert failed.status_code == 503, failed.text
    assert not list(tmp_path.iterdir())
    assert requester.get(url).json() == {"items": []}

    store = LocalStorage(tmp_path)
    good_app = create_app(AuthService(database), SETTINGS, attachment_storage=store)
    retry = TestClient(good_app, base_url=ORIGIN, cookies=dict(requester.cookies))
    ok = retry.post(url, headers=command, json={"files": [FILE, FILE]})
    assert ok.status_code == 201, ok.text
    now = datetime.now(UTC)
    _, contents = reserve(
        database, [("orphan.pdf", "application/pdf", PDF)], now - timedelta(hours=2)
    )
    key = next(iter(contents))
    store.put(key, PDF, "application/pdf")
    reconcile(database, store, now)
    assert not (tmp_path / key.hex).exists()
    assert len(list(tmp_path.iterdir())) == 2
    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == 1
        assert db.scalar(select(func.count()).select_from(Attachment)) == 2


def test_attachment_openapi_runtime_matches_repository() -> None:
    published = json.loads(
        (Path(__file__).resolve().parents[3] / "docs/api/openapi.json").read_text(
            encoding="utf-8"
        )
    )
    runtime = create_app(settings=SETTINGS).openapi()
    for path in ("/tickets/{id}/attachments", "/attachments/{id}/download"):
        expected = published["paths"][path]
        actual = runtime["paths"]["/api/v1" + path]
        assert set(expected) == set(actual)
        for method, operation in actual.items():
            assert {
                key: value
                for key, value in expected[method].items()
                if not key.startswith("x-")
            } == operation
    for name in ("AttachmentBatch", "AttachmentView"):
        assert (
            runtime["components"]["schemas"][name]
            == published["components"]["schemas"][name]
        )
