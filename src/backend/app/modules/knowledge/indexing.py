"""Version-bound pgvector indexing with metered embedding calls."""

import asyncio
from dataclasses import dataclass
from hashlib import sha256
from math import hypot, isfinite
from uuid import UUID, uuid5

from sqlalchemy import ForeignKey, String, Text, cast, select, type_coerce
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.sql.elements import BindParameter, ColumnElement
from sqlalchemy.types import UserDefinedType

from app.infrastructure.clock import Clock
from app.infrastructure.database import Database
from app.infrastructure.models import Base, DomainEvent
from app.modules.automation.budget import BudgetRejected
from app.modules.automation.provider import (
    Embedding,
    Mode,
    ProviderInput,
    ProviderLimits,
    ProviderTransport,
    SourceInput,
)
from app.modules.automation.provider_execution import execute_provider_call
from app.modules.knowledge.sources import Article, ArticleVersion, record_index_outcome
from app.workers.delivery import Handler

DIMENSIONS = 768
PARSER_REVISION = 1
INDEX_PURPOSE = "knowledge.index_lifecycle"


class Vector(UserDefinedType[str]):
    cache_ok = True

    def get_col_spec(self, **kw: object) -> str:
        return f"public.vector({DIMENSIONS})"

    def bind_expression(self, bindvalue: BindParameter[str]) -> ColumnElement[str]:
        return cast(type_coerce(bindvalue, String()), self)


class IndexedChunk(Base):
    __tablename__ = "knowledge_index_chunk"

    article_id: Mapped[UUID] = mapped_column(
        ForeignKey("knowledge_article.id"), primary_key=True
    )
    index_revision: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    parser_revision: Mapped[int] = mapped_column(primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    source_version: Mapped[int]
    start_offset: Mapped[int]
    end_offset: Mapped[int]
    digest: Mapped[str] = mapped_column(String(64))
    excerpt: Mapped[str] = mapped_column(Text)
    vector: Mapped[str] = mapped_column(Vector())


@dataclass(frozen=True)
class Segment:
    start: int
    end: int
    excerpt: str
    digest: str


def segments(text: str) -> list[Segment]:
    """Bound windows by UTF-8 bytes and prefer paragraph boundaries."""
    result = []
    start = 0
    while start < len(text):
        end = start
        length = 0
        while end < len(text):
            width = len(text[end].encode("utf-8"))
            if length + width > 512:
                break
            length += width
            end += 1
        if end < len(text):
            boundary = text.rfind("\n\n", start + (end - start) // 2, end)
            if boundary >= 0:
                end = boundary + 2
        content = text[start:end]
        if content.strip():
            result.append(
                Segment(start, end, content, sha256(content.encode()).hexdigest())
            )
        if end == len(text):
            break
        next_start = end
        while next_start > start + 1 and len(text[next_start - 1 : end].encode()) <= 64:
            next_start -= 1
        start = next_start
    return result


@dataclass(frozen=True)
class EmbeddingProfile:
    window_id: UUID
    limits: ProviderLimits
    transport: ProviderTransport
    source_ids: frozenset[UUID]
    public_only: bool = False

    def __post_init__(self) -> None:
        if (
            len(self.limits.model_id) > 100
            or self.limits.embedding_dimensions != DIMENSIONS
        ):
            raise ValueError("Embedding dimensions do not match the pilot index.")


async def embed(
    database: Database,
    profile: EmbeddingProfile,
    intent: UUID,
    excerpt: SourceInput,
    mode: Mode,
    clock: Clock,
) -> str | None:
    request = ProviderInput(
        mode=mode,
        operation="embedding",
        instruction="Embed the supplied text as data.",
        sources=(excerpt,),
    )
    for attempt in (1, 2):
        try:
            reply = await execute_provider_call(
                database,
                profile.window_id,
                intent,
                attempt,
                profile.transport,
                request,
                profile.limits,
                clock,
            )
        except (BudgetRejected, ValueError):
            return None
        if reply.status == "succeeded" and isinstance(reply.output, Embedding):
            values = reply.output.values
            norm = hypot(*values)
            if not norm or not isfinite(norm):
                return None
            return "[" + ",".join(str(value / norm) for value in values) + "]"
        if reply.status not in ("timeout", "unavailable"):
            return None
    return None


def current(article: Article | None, revision: int, version: int) -> bool:
    return (
        article is not None
        and article.retired_at is None
        and article.index_revision == revision
        and article.published_version == version
    )


def build_index_handler(
    database: Database,
    profile: EmbeddingProfile,
    clock: Clock,
) -> Handler:
    def handle(
        session: Session, event: DomainEvent
    ) -> dict[str, str | int | bool | None]:
        if event.aggregate_type != "knowledge":
            return {"status": "ignored"}
        article_id, revision = event.aggregate_id, event.aggregate_version
        model = profile.limits.model_id
        version = event.payload.get("version")
        if type(version) is not int:
            return {"status": "ignored"}
        article = session.get(Article, article_id)
        if article is None or article.index_revision != revision:
            return {"status": "stale"}
        if article.retired_at is not None:
            return {"status": "revoked"}
        if not current(article, revision, version):
            return {"status": "stale"}
        if article_id not in profile.source_ids:
            return {"status": "not_enabled"}
        source = session.get(ArticleVersion, (article_id, version))
        if source is None or source.published_at is None:
            return {"status": "stale"}
        chunks = segments(source.content)
        if not chunks:
            record_index_outcome(session, article_id, revision, version, "Failed")
            return {"status": "failed"}

        for ordinal, chunk in enumerate(chunks):
            key = (article_id, revision, model, PARSER_REVISION, ordinal)
            with database.session() as db:
                if not current(db.get(Article, article_id), revision, version):
                    return {"status": "stale"}
                saved = db.get(IndexedChunk, key)
                if saved is not None:
                    if saved.digest != chunk.digest:
                        return {"status": "inconsistent"}
                    continue
            intent = uuid5(
                article_id,
                f"{revision}:{model}:{PARSER_REVISION}:{ordinal}:{chunk.digest}",
            )
            vector = asyncio.run(
                embed(
                    database,
                    profile,
                    intent,
                    SourceInput(id=article_id, version=version, excerpt=chunk.excerpt),
                    "background",
                    clock,
                )
            )
            if vector is None:
                updated = record_index_outcome(
                    session, article_id, revision, version, "Failed"
                )
                return {"status": "failed" if updated else "stale"}
            with database.transaction() as db:
                live = db.get(Article, article_id, with_for_update=True)
                if not current(live, revision, version):
                    return {"status": "stale"}
                db.execute(
                    insert(IndexedChunk)
                    .values(
                        article_id=article_id,
                        index_revision=revision,
                        model_id=model,
                        parser_revision=PARSER_REVISION,
                        ordinal=ordinal,
                        source_version=version,
                        start_offset=chunk.start,
                        end_offset=chunk.end,
                        digest=chunk.digest,
                        excerpt=chunk.excerpt,
                        vector=vector,
                    )
                    .on_conflict_do_nothing()
                )

        observed = session.execute(
            select(IndexedChunk.ordinal, IndexedChunk.digest)
            .where(
                IndexedChunk.article_id == article_id,
                IndexedChunk.index_revision == revision,
                IndexedChunk.model_id == model,
                IndexedChunk.parser_revision == PARSER_REVISION,
                IndexedChunk.source_version == version,
            )
            .order_by(IndexedChunk.ordinal)
        ).all()
        if [(row.ordinal, row.digest) for row in observed] != [
            (i, item.digest) for i, item in enumerate(chunks)
        ]:
            record_index_outcome(session, article_id, revision, version, "Failed")
            return {"status": "inconsistent"}
        if record_index_outcome(session, article_id, revision, version, "Ready"):
            session.get_one(Article, article_id).index_model = model
            return {"status": "ready", "chunks": len(chunks)}
        return {"status": "stale"}

    return handle
