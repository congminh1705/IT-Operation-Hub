"""Live ACL filters for source retrieval and citation output."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Select, String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.infrastructure.database import Database
from app.modules.auth.models import Account
from app.modules.knowledge.sources import Article, ArticleVersion, KnowledgeView, view
from app.modules.organization.models import Team, TeamMember
from app.modules.tickets.assignment import TicketCommandRejected


@dataclass(frozen=True)
class SourceSnapshot:
    article_id: UUID
    article_revision: int
    version: int
    digest: str
    title: str
    content: str


class KnowledgeViewPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[KnowledgeView]
    total: int
    page: int
    page_size: int


def readable_sources(actor_id: UUID) -> Select[Article, ArticleVersion]:
    teams = (
        select(TeamMember.team_id)
        .join(Team, Team.id == TeamMember.team_id)
        .where(
            TeamMember.account_id == actor_id,
            TeamMember.active.is_(True),
            Team.active.is_(True),
            Article.acl["teams"].has_key(cast(TeamMember.team_id, String)),
        )
        .correlate(Article)
    )
    return (
        select(Article, ArticleVersion)
        .join(
            ArticleVersion,
            (ArticleVersion.article_id == Article.id)
            & (ArticleVersion.version == Article.published_version),
        )
        .join(Account, Account.id == actor_id)
        .where(
            Account.active.is_(True),
            Article.retired_at.is_(None),
            ArticleVersion.published_at.is_not(None),
            or_(
                Article.acl["users"].has_key(str(actor_id)),
                Article.acl["roles"].has_key(Account.role),
                teams.exists(),
            ),
        )
    )


def search_rows(actor_id: UUID, query: str | None) -> Select[Article, ArticleVersion]:
    rows = readable_sources(actor_id)
    if query:
        rows = rows.where(
            or_(
                Article.title.icontains(query, autoescape=True),
                ArticleVersion.content.icontains(query, autoescape=True),
            )
        )
    return rows.order_by(Article.title, Article.id)


def search_knowledge(
    db: Session, actor_id: UUID, query: str | None, page: int, page_size: int
) -> KnowledgeViewPage:
    rows = search_rows(actor_id, query)
    total = (
        db.scalar(select(func.count()).select_from(rows.order_by(None).subquery())) or 0
    )
    return KnowledgeViewPage(
        items=[
            view(article, cite=True)
            for article, _ in db.execute(
                rows.offset((page - 1) * page_size).limit(page_size)
            )
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_knowledge_version(
    db: Session, actor_id: UUID, article_id: UUID, version: int
) -> KnowledgeView:
    row = db.execute(
        readable_sources(actor_id).where(
            Article.id == article_id, ArticleVersion.version == version
        )
    ).one_or_none()
    if row is None:
        raise TicketCommandRejected(404, "NOT_FOUND")
    return view(*row, cite=True)


def prepare_knowledge_sources(
    database: Database,
    actor_id: UUID,
    query: str,
    *,
    limit: int = 10,
) -> tuple[SourceSnapshot, ...]:
    if not query.strip() or len(query) > 200 or not 1 <= limit <= 25 or chr(0) in query:
        raise ValueError("Invalid knowledge search.")
    with database.session() as db:
        return tuple(
            SourceSnapshot(
                article.id,
                article.revision,
                version.version,
                version.digest,
                article.title,
                version.content,
            )
            for article, version in db.execute(
                search_rows(actor_id, query.strip()).limit(limit)
            )
        )


def sources_still_readable(
    database: Database,
    actor_id: UUID,
    sources: tuple[SourceSnapshot, ...],
) -> bool:
    """Revalidate the whole source set in a fresh statement before exposing output."""
    if not sources:
        return False
    expected = {
        (item.article_id, item.article_revision, item.version, item.digest)
        for item in sources
    }
    with database.session() as db:
        rows = db.execute(
            readable_sources(actor_id).where(
                Article.id.in_({item.article_id for item in sources})
            )
        )
        return expected == {
            (article.id, article.revision, version.version, version.digest)
            for article, version in rows
        }
