"""Store human-confirmed specialist task action previews and receipts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0047_task_actions"
down_revision = "0046_ticket_actions"


def upgrade() -> None:
    op.create_table(
        "assistant_task_action",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("assistant_conversation.id", ondelete="SET NULL"),
        ),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("work_task.id"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("task_version", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", JSONB()),
        sa.Column("receipt", JSONB()),
    )
    op.create_index(
        "ix_assistant_task_action_expires_at", "assistant_task_action", ["expires_at"]
    )


def downgrade() -> None:
    op.drop_table("assistant_task_action")
