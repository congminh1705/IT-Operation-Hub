"""Persist version and model scoped pgvector chunks."""

from alembic import op

revision = "0043_knowledge_vectors"
down_revision = "0042_knowledge_index_state"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    op.execute("ALTER TABLE knowledge_article ADD COLUMN index_model varchar(100)")
    op.execute("""
        CREATE TABLE knowledge_index_chunk (
            article_id uuid NOT NULL REFERENCES knowledge_article(id),
            index_revision integer NOT NULL,
            model_id varchar(100) NOT NULL,
            parser_revision integer NOT NULL,
            ordinal integer NOT NULL,
            source_version integer NOT NULL,
            start_offset integer NOT NULL,
            end_offset integer NOT NULL,
            digest varchar(64) NOT NULL,
            excerpt text NOT NULL,
            vector public.vector(768) NOT NULL,
            PRIMARY KEY (article_id, index_revision, model_id, parser_revision, ordinal),
            FOREIGN KEY (article_id, source_version)
                REFERENCES knowledge_article_version(article_id, version),
            CHECK (start_offset >= 0 AND end_offset > start_offset AND ordinal >= 0)
        )
    """)


def downgrade() -> None:
    op.drop_table("knowledge_index_chunk")
    op.drop_column("knowledge_article", "index_model")
