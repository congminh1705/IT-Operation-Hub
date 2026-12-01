"""Persist independent SLA scans and downstream recipient intents."""

import sqlalchemy as sa
from alembic import op

revision = "0039_sla_scan"
down_revision = "0038_asset_lifecycle"


def upgrade() -> None:
    op.add_column(
        "ticket_sla_breach", sa.Column("crossed_at", sa.DateTime(timezone=True))
    )
    op.create_table(
        "sla_scan_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("last_completed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "sla_notification_intent",
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("ticket.id"), primary_key=True),
        sa.Column("adjustment_revision", sa.Integer(), primary_key=True),
        sa.Column("clock_type", sa.String(10), primary_key=True),
        sa.Column("threshold", sa.Integer(), primary_key=True),
        sa.Column(
            "recipient_id",
            sa.Uuid(),
            sa.ForeignKey("auth_account.id"),
            primary_key=True,
        ),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("crossed_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("sla_notification_intent")
    op.drop_table("sla_scan_state")
    op.drop_column("ticket_sla_breach", "crossed_at")
