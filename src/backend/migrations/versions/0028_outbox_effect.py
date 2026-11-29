"""Persist the committed result for outbox replay."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0028_outbox_effect"
down_revision = "0027_automation_policies"


def upgrade() -> None:
    op.add_column("outbox_delivery", sa.Column("effect", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("outbox_delivery", "effect")
