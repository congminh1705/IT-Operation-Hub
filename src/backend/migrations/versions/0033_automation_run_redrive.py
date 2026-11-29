"""Add an audited, bounded redrive generation for the same outbox identity."""

import sqlalchemy as sa
from alembic import op

revision = "0033_automation_run_redrive"
down_revision = "0032_affected_work_indexes"


def upgrade() -> None:
    op.add_column(
        "outbox_delivery",
        sa.Column("redrive_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_outbox_redrive_count", "outbox_delivery", "redrive_count BETWEEN 0 AND 1"
    )


def downgrade() -> None:
    op.drop_constraint("ck_outbox_redrive_count", "outbox_delivery", type_="check")
    op.drop_column("outbox_delivery", "redrive_count")
