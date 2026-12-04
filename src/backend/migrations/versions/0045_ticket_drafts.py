"""Keep the exact ticket preview and its durable native outcome."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0045_ticket_drafts"
down_revision = "0044_private_assistant"


def upgrade() -> None:
    op.create_table(
        "assistant_ticket_draft",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("assistant_conversation.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", JSONB()),
        sa.Column("files", JSONB(), nullable=False),
        sa.Column("intake", JSONB(), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("ticket.id"), unique=True),
    )
    op.create_index(
        "ix_assistant_ticket_draft_owner_id", "assistant_ticket_draft", ["owner_id"]
    )
    op.create_index(
        "ix_assistant_ticket_draft_expires_at", "assistant_ticket_draft", ["expires_at"]
    )


def downgrade() -> None:
    op.drop_table("assistant_ticket_draft")
