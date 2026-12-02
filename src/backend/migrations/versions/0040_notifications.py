"""Persist recipient inbox and checkpoint SLA intent delivery."""

import sqlalchemy as sa
from alembic import op

revision = "0040_notifications"
down_revision = "0039_sla_scan"


def upgrade() -> None:
    op.create_table(
        "notification",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source_key", sa.String(200), nullable=False),
        sa.Column(
            "recipient_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint(
            "source_key", "recipient_id", name="uq_notification_source_recipient"
        ),
    )
    op.create_index(
        "ix_notification_inbox", "notification", ["recipient_id", "created_at", "id"]
    )
    op.add_column(
        "sla_notification_intent", sa.Column("processed_at", sa.DateTime(timezone=True))
    )
    op.create_index(
        "ix_sla_intent_pending",
        "sla_notification_intent",
        ["detected_at"],
        postgresql_where=sa.text("processed_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_sla_intent_pending", table_name="sla_notification_intent")
    op.drop_column("sla_notification_intent", "processed_at")
    op.drop_table("notification")
