"""Versioned knowledge source permissions and publication."""

from datetime import datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, ForeignKey, String, Text, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.infrastructure.clock import Clock, read_utc
from app.infrastructure.commands import CommandResult
from app.infrastructure.events import (
    Actor,
    SafeFacts,
    Target,
    enqueue_event,
    write_audit,
)
from app.infrastructure.models import Base
from app.modules.auth.models import Account
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected

type Capability = Literal["author", "publish", "access"]
type ReaderRole = Literal["REQUESTER", "TECHNICIAN", "IT_MANAGER", "ADMIN"]


class Article(Base):
    __tablename__ = "knowledge_article"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    collection_id: Mapped[UUID] = mapped_column(index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))
    title: Mapped[str] = mapped_column(String(180))
    revision: Mapped[int]
    published_version: Mapped[int | None]
    acl: Mapped[dict[str, list[str]]] = mapped_column(JSONB)
    index_state: Mapped[str] = mapped_column(String(20), server_default="NotIndexed")
    index_model: Mapped[str | None] = mapped_column(String(100))
    index_revision: Mapped[int] = mapped_column(server_default="0")
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ArticleVersion(Base):
    __tablename__ = "knowledge_article_version"

    article_id: Mapped[UUID] = mapped_column(
        ForeignKey("knowledge_article.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(String(64))
    authored_by: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))
    published_by: Mapped[UUID | None] = mapped_column(ForeignKey("auth_account.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeGrant(Base):
    __tablename__ = "knowledge_grant"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    collection_id: Mapped[UUID]
    article_id: Mapped[UUID | None] = mapped_column(ForeignKey("knowledge_article.id"))
    grantee_id: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"), index=True)
    granted_by: Mapped[UUID] = mapped_column(ForeignKey("auth_account.id"))
    capability: Mapped[str] = mapped_column(String(12))
    version: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=180)
    collection_id: UUID


class KnowledgeCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expectedVersion: int = Field(ge=1, strict=True)


class KnowledgeVersionCreate(KnowledgeCommand):
    content: str = Field(min_length=1, max_length=100_000)


class KnowledgePublish(KnowledgeCommand):
    version: int = Field(ge=1, strict=True)


class KnowledgeACLCommand(KnowledgeCommand):
    reader_user_ids: list[UUID] = Field(max_length=100)
    reader_team_ids: list[UUID] = Field(max_length=50)
    reader_roles: list[ReaderRole] = Field(max_length=4)
    reason: str = Field(min_length=10, max_length=500)


class KnowledgeRetire(KnowledgeCommand):
    reason: str = Field(min_length=10, max_length=500)


class KnowledgeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    revision: int
    title: str
    state: Literal["Draft", "Published", "Retired"]
    version: int | None = None
    content: str | None = None
    digest: str | None = None
    published_at: datetime | None = None
    index_state: str
    published_version: int | None
    source_reference: str | None


class KnowledgeManagementItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    article: KnowledgeView
    capabilities: list[str]


class KnowledgeManagementPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[KnowledgeManagementItem]
    collections: list[UUID]
    total: int
    page: int
    page_size: int


def management_page(db: Session, actor: Account, clock: Clock, page: int, page_size: int) -> KnowledgeManagementPage:
    if actor.role not in MANAGEMENT:
        raise TicketCommandRejected(403, "FORBIDDEN")
    grants = list(db.scalars(select(KnowledgeGrant).where(
        KnowledgeGrant.grantee_id == actor.id,
        KnowledgeGrant.revoked_at.is_(None),
        KnowledgeGrant.expires_at > read_utc(clock),
        KnowledgeGrant.granted_by.in_(select(Account.id).where(Account.active.is_(True), Account.role == "ADMIN")),
    )))
    def allowed(article: Article) -> list[str]:
        return sorted({g.capability for g in grants if g.collection_id == article.collection_id and (g.article_id is None or g.article_id == article.id)})
    # Only live granted collections are scanned; filter before count/pagination.
    rows = db.scalars(select(Article).where(Article.collection_id.in_({g.collection_id for g in grants})).order_by(Article.title, Article.id))
    items = [KnowledgeManagementItem(article=view(row), capabilities=caps) for row in rows if (caps := allowed(row))]
    return KnowledgeManagementPage(items=items[(page-1)*page_size:page*page_size], collections=sorted({g.collection_id for g in grants if g.article_id is None and g.capability == "author"}, key=str), total=len(items), page=page, page_size=page_size)


def scoped_grant(
    db: Session,
    actor: Account,
    collection_id: UUID,
    article_id: UUID | None,
    capability: Capability,
    now: datetime,
) -> bool:
    if not actor.active or actor.role not in MANAGEMENT:
        return False
    candidates = db.scalars(
        select(KnowledgeGrant)
        .where(
            KnowledgeGrant.collection_id == collection_id,
            KnowledgeGrant.grantee_id == actor.id,
            KnowledgeGrant.capability == capability,
            KnowledgeGrant.expires_at > now,
            KnowledgeGrant.revoked_at.is_(None),
            or_(
                KnowledgeGrant.article_id.is_(None),
                KnowledgeGrant.article_id == article_id,
            ),
        )
        .order_by(KnowledgeGrant.id)
        .with_for_update()
    )
    for grant in candidates:
        grantor = db.get(Account, grant.granted_by, populate_existing=True)
        if grantor is not None and grantor.active and grantor.role == "ADMIN":
            return True
    return False


def require_grant(
    db: Session,
    actor: Account,
    collection_id: UUID,
    article_id: UUID | None,
    capability: Capability,
    clock: Clock,
) -> None:
    if not scoped_grant(
        db, actor, collection_id, article_id, capability, read_utc(clock)
    ):
        raise TicketCommandRejected(403, "KNOWLEDGE_GRANT_REQUIRED")


def view(
    article: Article, version: ArticleVersion | None = None, *, cite: bool = False
) -> KnowledgeView:
    state: Literal["Draft", "Published", "Retired"] = "Draft"
    if article.retired_at is not None:
        state = "Retired"
    elif article.published_version is not None:
        state = "Published"
    return KnowledgeView(
        id=article.id,
        revision=article.revision,
        title=article.title,
        state=state,
        version=version.version if version else article.published_version,
        content=version.content if version else None,
        digest=version.digest if version else None,
        published_at=version.published_at if version else None,
        index_state=(
            article.index_state
            if version is None or version.version == article.published_version
            else "NotIndexed"
        ),
        published_version=article.published_version,
        source_reference=(
            f"/api/v1/knowledge/{article.id}/versions/{article.published_version}"
            if cite and state == "Published"
            else None
        ),
    )


def write_article(
    db: Session,
    actor: Account,
    id: UUID,
    expected: int,
    capability: Capability,
    clock: Clock,
) -> Article:
    found = db.get(Article, id)
    if found is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    require_grant(db, actor, found.collection_id, id, capability, clock)
    article = db.get_one(Article, id, with_for_update=True, populate_existing=True)
    if article.revision != expected or article.retired_at is not None:
        raise TicketCommandRejected(409, "STALE_KNOWLEDGE_REVISION")
    return article


def log_change(
    db: Session, actor: Account, article: Article, action: str, clock: Clock
) -> None:
    write_audit(
        db,
        actor=Actor("user", actor.id),
        action=action,
        target=Target("knowledge", article.id),
        before=SafeFacts(version=article.revision - 1 or None),
        after=SafeFacts(version=article.revision),
        clock=clock,
    )


def create_article(
    db: Session, actor: Account, body: KnowledgeCreate, clock: Clock
) -> CommandResult:
    require_grant(db, actor, body.collection_id, None, "author", clock)
    if chr(0) in body.title:
        raise TicketCommandRejected(422, "INVALID_KNOWLEDGE_TITLE")
    article = Article(
        id=uuid4(),
        collection_id=body.collection_id,
        owner_id=actor.id,
        title=body.title,
        revision=1,
        index_state="NotIndexed",
        acl={"users": [], "teams": [], "roles": []},
    )
    db.add(article)
    log_change(db, actor, article, "knowledge.article_created", clock)
    return CommandResult(article.id, article.revision)


def create_version(
    db: Session,
    actor: Account,
    id: UUID,
    body: KnowledgeVersionCreate,
    clock: Clock,
) -> CommandResult:
    article = write_article(db, actor, id, body.expectedVersion, "author", clock)
    if chr(0) in body.content:
        raise TicketCommandRejected(422, "INVALID_KNOWLEDGE_CONTENT")
    latest = (
        db.scalar(
            select(func.max(ArticleVersion.version)).where(
                ArticleVersion.article_id == id
            )
        )
        or 0
    )
    db.add(
        ArticleVersion(
            article_id=id,
            version=latest + 1,
            content=body.content,
            digest=sha256(body.content.encode("utf-8")).hexdigest(),
            authored_by=actor.id,
        )
    )
    article.revision += 1
    log_change(db, actor, article, "knowledge.version_created", clock)
    return CommandResult(id, article.revision)


def publish(
    db: Session,
    actor: Account,
    id: UUID,
    body: KnowledgePublish,
    clock: Clock,
) -> CommandResult:
    article = write_article(db, actor, id, body.expectedVersion, "publish", clock)
    version = db.get(ArticleVersion, (id, body.version))
    if (
        version is None
        or version.published_at is not None
        or body.version <= (article.published_version or 0)
    ):
        raise TicketCommandRejected(409, "KNOWLEDGE_VERSION_UNAVAILABLE")
    version.published_by = actor.id
    version.published_at = read_utc(clock)
    article.published_version = version.version
    article.revision += 1
    article.index_state = "Pending"
    log_change(db, actor, article, "knowledge.published", clock)
    index_intent(db, actor, article, "knowledge.index_requested", clock)
    return CommandResult(id, article.revision)


def change_access(
    db: Session,
    actor: Account,
    id: UUID,
    body: KnowledgeACLCommand,
    clock: Clock,
) -> CommandResult:
    article = write_article(db, actor, id, body.expectedVersion, "access", clock)
    if chr(0) in body.reason:
        raise TicketCommandRejected(422, "INVALID_KNOWLEDGE_REASON")
    article.acl = {
        "users": sorted({str(value) for value in body.reader_user_ids}),
        "teams": sorted({str(value) for value in body.reader_team_ids}),
        "roles": sorted(set(body.reader_roles)),
    }
    article.revision += 1
    log_change(db, actor, article, "knowledge.access_changed", clock)
    if article.published_version is not None:
        article.index_state = "Pending"
        index_intent(db, actor, article, "knowledge.access_changed", clock)
    return CommandResult(id, article.revision)


def project_write(
    db: Session,
    actor: Account,
    id: UUID,
    capability: Capability,
    clock: Clock,
) -> KnowledgeView:
    article = db.get_one(Article, id)
    require_grant(db, actor, article.collection_id, id, capability, clock)
    return view(article)


def index_intent(
    db: Session, actor: Account, article: Article, event_type: str, clock: Clock
) -> None:
    article.index_revision = article.revision
    enqueue_event(
        db,
        actor=Actor("user", actor.id),
        target=Target("knowledge", article.id),
        event_type=event_type,
        schema_version=1,
        aggregate_version=article.revision,
        correlation_id=article.id,
        handlers=("knowledge.index_lifecycle",),
        facts=SafeFacts(
            version=article.published_version, active=article.retired_at is None
        ),
        clock=clock,
    )


def retire(
    db: Session, actor: Account, id: UUID, body: KnowledgeRetire, clock: Clock
) -> CommandResult:
    article = write_article(db, actor, id, body.expectedVersion, "publish", clock)
    if article.published_version is None:
        raise TicketCommandRejected(409, "KNOWLEDGE_NOT_PUBLISHED")
    if chr(0) in body.reason:
        raise TicketCommandRejected(422, "INVALID_KNOWLEDGE_REASON")
    article.retired_at = read_utc(clock)
    article.index_state = "Revoked"
    article.revision += 1
    log_change(db, actor, article, "knowledge.retired", clock)
    index_intent(db, actor, article, "knowledge.retired", clock)
    return CommandResult(id, article.revision)


class EditorialView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    article: KnowledgeView
    versions: list[KnowledgeView]
    acl: dict[str, list[str]] | None
    capabilities: list[Capability] = Field(default_factory=list)


def editorial(
    db: Session, actor: Account, id: UUID, clock: Clock, page: int, page_size: int
) -> EditorialView:
    article = db.get(Article, id)
    if article is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    now = read_utc(clock)
    access = scoped_grant(db, actor, article.collection_id, id, "access", now)
    can_edit = scoped_grant(
        db, actor, article.collection_id, id, "author", now
    ) or scoped_grant(db, actor, article.collection_id, id, "publish", now)
    if not access and not can_edit:
        raise TicketCommandRejected(404, "NOT_FOUND")
    rows = (
        db.scalars(
            select(ArticleVersion)
            .where(ArticleVersion.article_id == id)
            .order_by(ArticleVersion.version.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        if can_edit
        else ()
    )
    return EditorialView(
        article=view(article),
        versions=[view(article, version) for version in rows],
        acl=article.acl if access else None,
        capabilities=[capability for capability in ("author", "publish", "access") if scoped_grant(db, actor, article.collection_id, id, capability, now)],
    )


def record_index_outcome(
    db: Session,
    article_id: UUID,
    revision: int,
    version: int,
    state: Literal["Ready", "Failed"],
) -> bool:
    # Consumers must keep this row lock until their version-bound effects commit.
    article = db.get(Article, article_id, with_for_update=True, populate_existing=True)
    if (
        article is None
        or article.retired_at is not None
        or article.index_revision != revision
        or article.published_version != version
    ):
        return False
    article.index_state = state
    return True
