"""First-run synthetic fixtures for the private local Compose database only."""

import os
import re
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.infrastructure.clock import utc_now
from app.infrastructure.database import Database, create_database_engine
from app.migrate import migrate_release
from app.modules.assistant.service import provider_configured, update_settings
from app.modules.assistant.storage import AssistantConfig, AssistantSettingsUpdate
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.automation.budget import QuotaWindow
from app.modules.automation.gemini_demo import MODEL_ID
from app.modules.knowledge import sources as kb
from app.modules.knowledge.indexing import INDEX_PURPOSE, build_index_handler
from app.modules.organization.models import Department, Team, TeamMember
from app.modules.tickets.categories import TicketCategory
from app.workers.delivery import claim_due, consume
from local_runtime.pilot import (
    COLLECTION,
    EMBED,
    GUIDE,
    ROLES,
    WINDOW,
    local_id,
    profile,
)


def initial_emails() -> dict[str, str]:
    emails: dict[str, str] = {
        role: os.environ[f"ITOH_LOCAL_{role}_EMAIL"].strip().lower() for role in ROLES
    }
    if len(set(emails.values())) != len(ROLES) or any(
        not re.fullmatch(r"[a-z0-9_+-]{1,64}@demo", email) for email in emails.values()
    ):
        raise ValueError("Use distinct local accounts under @demo")
    return emails


def prepare(database: Database) -> None:
    now = utc_now()
    with database.transaction() as db:
        if db.get(Department, local_id("IT")) is not None:
            return
        if db.scalar(select(Account.id).limit(1)) is not None:
            raise RuntimeError("Refusing to seed an existing account database")
        emails = initial_emails()
        password = os.environ["ITOH_LOCAL_PASSWORD"]
        if len(password) < 16:
            raise ValueError("Generate a local password of at least 16 characters")
        db.add(
            Department(
                id=local_id("IT"),
                name="Công nghệ thông tin",
                code="IT",
                name_key="công nghệ thông tin",
                version=1,
                active=True,
            )
        )
        db.add(
            Team(
                id=local_id("team"),
                name="Hỗ trợ IT",
                name_key="hỗ trợ it",
                intake=True,
                active=True,
                version=1,
            )
        )
        db.add(
            TicketCategory(
                id=local_id("network"),
                code="NET",
                name="Mạng",
                name_key="mạng",
                active=True,
                version=1,
            )
        )
        db.flush()
        for role in ROLES:
            db.add(
                Account(
                    id=local_id(role),
                    email=emails[role],
                    display_name="Local " + role,
                    role=role,
                    active=True,
                    version=1,
                    department_id=local_id("IT"),
                    password_hash=AuthService(database).hasher.hash(password),
                )
            )
        db.flush()
        db.add(
            TeamMember(
                team_id=local_id("team"), account_id=local_id("TECHNICIAN"), active=True
            )
        )
        for role in ("ADMIN", "IT_MANAGER"):
            for ability in ("author", "access", "publish"):
                db.add(
                    kb.KnowledgeGrant(
                        id=uuid4(),
                        collection_id=COLLECTION,
                        grantee_id=local_id(role),
                        granted_by=local_id("ADMIN"),
                        capability=ability,
                        version=1,
                        expires_at=now + timedelta(days=30),
                    )
                )
        db.flush()
        admin = db.get_one(Account, local_id("ADMIN"))
        article = kb.create_article(
            db,
            admin,
            kb.KnowledgeCreate(collection_id=COLLECTION, title="Sao Mai - Wi-Fi"),
            utc_now,
        )
        db.flush()
        kb.create_version(
            db,
            admin,
            article.id,
            kb.KnowledgeVersionCreate(expectedVersion=1, content=GUIDE),
            utc_now,
        )
        db.flush()
        kb.change_access(
            db,
            admin,
            article.id,
            kb.KnowledgeACLCommand(
                expectedVersion=2,
                reader_user_ids=[],
                reader_team_ids=[],
                reader_roles=list(ROLES),
                reason="Local synthetic guide",
            ),
            utc_now,
        )
        db.flush()
        kb.publish(
            db,
            admin,
            article.id,
            kb.KnowledgePublish(expectedVersion=3, version=1),
            utc_now,
        )


def enable_pilot(database: Database) -> None:
    pilot = profile(database)
    if pilot is None:
        return
    now = utc_now()
    with database.transaction() as db:
        if db.get(QuotaWindow, WINDOW) is None:
            db.add(
                QuotaWindow(
                    id=WINDOW,
                    account_scope=local_id("gemini"),
                    starts_at=now,
                    expires_at=now + timedelta(days=7),
                    verified_until=now + timedelta(days=7),
                    enabled=True,
                    verified_free=True,
                    model_ids={"generation": [MODEL_ID], "embedding": [EMBED]},
                    request_limit=20,
                    token_limit=100000,
                )
            )
    for claim in claim_due(
        database, (INDEX_PURPOSE,), utc_now(), aggregate_ids=pilot.embedding.source_ids
    ):
        consume(
            database,
            claim.delivery_id,
            claim.attempt,
            {INDEX_PURPOSE: build_index_handler(database, pilot.embedding, utc_now)},
            utc_now(),
        )
    with database.transaction() as db:
        if not provider_configured(db, pilot, utc_now()):
            print(
                "Gemini not ready. Other services can start. Inspect pilot quota and index state."
            )
            return
        # Respect a later explicit disable by the Admin.
        if db.get_one(AssistantConfig, 1).version == 1:
            update_settings(
                db,
                db.get_one(Account, local_id("ADMIN")),
                AssistantSettingsUpdate(
                    expectedVersion=1, enabled=True, reason="Local synthetic pilot only"
                ),
                pilot,
                utc_now,
            )


if __name__ == "__main__":
    engine = create_database_engine(os.environ["ITOH_DATABASE_DSN"])
    if engine.url.host != "db" or engine.url.database != "itoh_local":
        raise RuntimeError("Only the dedicated local Compose DB may be initialized")
    print(migrate_release(engine, os.environ["ITOH_ARTIFACT"]))
    database = Database(engine)
    prepare(database)
    enable_pilot(database)
    print("Local setup completed")
