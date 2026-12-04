"""Preserve confirmed card effects independently of private chat retention."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0046_ticket_actions"
down_revision = "0045_ticket_drafts"


def upgrade() -> None:
    op.create_table(
        "assistant_ticket_action",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("assistant_conversation.id", ondelete="SET NULL"),
        ),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("ticket.id"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("audience", sa.String(8), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("ticket_version", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", JSONB()),
        sa.Column("draft_turn_id", sa.Uuid()),
        sa.Column("result_id", sa.Uuid()),
    )
    op.create_index(
        "ix_assistant_ticket_action_owner_id", "assistant_ticket_action", ["owner_id"]
    )
    op.create_index(
        "ix_assistant_ticket_action_expires_at",
        "assistant_ticket_action",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_table("assistant_ticket_action")
