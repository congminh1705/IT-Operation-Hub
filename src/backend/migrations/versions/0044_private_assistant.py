"""Private conversations, bounded turns, and an independent assistant switch."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0044_private_assistant"
down_revision = "0043_knowledge_vectors"


def upgrade() -> None:
    op.create_table(
        "assistant_conversation",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("visibility", sa.String(8), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("ticket.id")),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("visibility IN ('PUBLIC', 'INTERNAL')"),
    )
    op.create_index(
        "ix_assistant_conversation_owner_id", "assistant_conversation", ["owner_id"]
    )
    op.create_table(
        "assistant_turn",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("assistant_conversation.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("request_key", sa.String(64), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text()),
        sa.Column("references", JSONB(), nullable=False),
        sa.Column("citations", JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("settings_version", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("conversation_id", "request_key"),
    )
    op.create_index(
        "ix_assistant_turn_conversation_id", "assistant_turn", ["conversation_id"]
    )
    op.create_index("ix_assistant_turn_created_at", "assistant_turn", ["created_at"])
    op.create_table(
        "assistant_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.CheckConstraint("id = 1"),
    )
    op.execute(
        "INSERT INTO assistant_settings (id, version, enabled) VALUES (1, 1, false)"
    )


def downgrade() -> None:
    op.drop_table("assistant_turn")
    op.drop_table("assistant_conversation")
    op.drop_table("assistant_settings")
