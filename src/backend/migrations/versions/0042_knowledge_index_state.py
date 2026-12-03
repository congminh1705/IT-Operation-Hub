"""Track publication independently of the external index lifecycle."""

import sqlalchemy as sa
from alembic import op

revision = "0042_knowledge_index_state"
down_revision = "0041_ticket_attachment"


def upgrade() -> None:
    op.add_column(
        "knowledge_article",
        sa.Column(
            "index_state", sa.String(20), nullable=False, server_default="NotIndexed"
        ),
    )
    op.add_column(
        "knowledge_article",
        sa.Column("index_revision", sa.Integer(), nullable=False, server_default="0"),
    )
    op.execute(
        "UPDATE knowledge_article SET index_state = 'Revoked' WHERE retired_at IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("knowledge_article", "index_revision")
    op.drop_column("knowledge_article", "index_state")
