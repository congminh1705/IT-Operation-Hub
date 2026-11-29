from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.service import AuthService
from app.modules.knowledge.sources import ArticleVersion, KnowledgeGrant

URL = "/api/v1/knowledge"


def test_publication_requires_separate_live_grants_and_immutable_source(
    database: Database,
) -> None:
    now = datetime.now(UTC)
    app = create_app(AuthService(database, clock=lambda: now), SETTINGS)
    author, publisher, ungranted = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    author_id, author_headers = actor(database, author, "IT_MANAGER")
    publisher_id, publisher_headers = actor(database, publisher, "ADMIN")
    _, ungranted_headers = actor(database, ungranted, "ADMIN")
    collection = uuid4()
    request = {
        "collection_id": str(collection),
        "title": "Synthetic workstation checklist",
    }
    assert command(ungranted, URL, ungranted_headers, request).status_code == 403
    with database.transaction() as db:
        for account_id, capability in (
            (author_id, "author"),
            (publisher_id, "publish"),
        ):
            db.add(
                KnowledgeGrant(
                    id=uuid4(),
                    collection_id=collection,
                    grantee_id=account_id,
                    granted_by=publisher_id,
                    capability=capability,
                    version=1,
                    expires_at=now + timedelta(hours=1),
                )
            )
    created = command(author, URL, author_headers, request)
    assert created.status_code == 201, created.text
    article_id = UUID(created.json()["id"])
    path = f"{URL}/{article_id}"
    content = "Synthetic source: check connectivity with the lab checklist."
    draft = command(
        author,
        path + "/versions",
        author_headers,
        {"expectedVersion": 1, "content": content},
    )
    assert draft.status_code == 201, draft.text
    publish = {"expectedVersion": 2, "version": 1}
    assert (
        command(author, path + "/publish", author_headers, publish).status_code == 403
    )
    published = command(publisher, path + "/publish", publisher_headers, publish)
    assert published.status_code == 200, published.text
    assert published.json()["state"] == "Published"
    assert published.json()["content"] is None
    with database.session() as db:
        row = db.get_one(ArticleVersion, (article_id, 1))
        assert (
            row.content == content
            and row.authored_by == author_id
            and row.published_by == publisher_id
        )
        assert len(row.digest) == 64
    with pytest.raises(IntegrityError, match="immutable"), database.transaction() as db:
        db.get_one(ArticleVersion, (article_id, 1)).content = "change published content"
