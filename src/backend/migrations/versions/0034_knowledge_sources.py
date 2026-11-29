"""Persist approved knowledge, revisions and explicit scoped capabilities."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0034_knowledge_sources"
down_revision = "0033_automation_run_redrive"


def upgrade() -> None:
    op.create_table(
        "knowledge_article",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("collection_id", sa.Uuid(), nullable=False),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("published_version", sa.Integer()),
        sa.Column("acl", JSONB(), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_knowledge_article_collection_id", "knowledge_article", ["collection_id"]
    )
    op.create_table(
        "knowledge_article_version",
        sa.Column(
            "article_id",
            sa.Uuid(),
            sa.ForeignKey("knowledge_article.id"),
            primary_key=True,
        ),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column(
            "authored_by", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("auth_account.id")),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "(published_by IS NULL) = (published_at IS NULL)",
            name="ck_knowledge_publication_pair",
        ),
    )
    op.create_foreign_key(
        "fk_knowledge_published_version",
        "knowledge_article",
        "knowledge_article_version",
        ["id", "published_version"],
        ["article_id", "version"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_table(
        "knowledge_grant",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("collection_id", sa.Uuid(), nullable=False),
        sa.Column("article_id", sa.Uuid(), sa.ForeignKey("knowledge_article.id")),
        sa.Column(
            "grantee_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column(
            "granted_by", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("capability", sa.String(12), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "capability IN ('author', 'publish', 'access')",
            name="ck_knowledge_capability",
        ),
    )
    op.create_index("ix_knowledge_grant_grantee_id", "knowledge_grant", ["grantee_id"])
    op.execute("""
        CREATE FUNCTION protect_published_knowledge() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.published_at IS NOT NULL THEN
                RAISE EXCEPTION 'Published source is immutable' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER immutable_published_knowledge
        BEFORE UPDATE OR DELETE ON knowledge_article_version
        FOR EACH ROW EXECUTE FUNCTION protect_published_knowledge()
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER immutable_published_knowledge ON knowledge_article_version"
    )
    op.execute("DROP FUNCTION protect_published_knowledge()")
    op.drop_table("knowledge_grant")
    op.drop_constraint(
        "fk_knowledge_published_version", "knowledge_article", type_="foreignkey"
    )
    op.drop_table("knowledge_article_version")
    op.drop_table("knowledge_article")
