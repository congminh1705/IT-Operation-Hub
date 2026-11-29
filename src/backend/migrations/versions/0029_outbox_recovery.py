"""Track terminal outbox failures without exposing broker payloads."""

import sqlalchemy as sa
from alembic import op

revision = "0029_outbox_recovery"
down_revision = "0028_outbox_effect"


def upgrade() -> None:
    op.add_column(
        "outbox_delivery", sa.Column("dead_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "outbox_delivery", sa.Column("failure_code", sa.String(40), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("outbox_delivery", "failure_code")
    op.drop_column("outbox_delivery", "dead_at")
