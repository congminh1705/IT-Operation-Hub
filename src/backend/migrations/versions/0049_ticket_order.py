"""Support newest-first queue pages with a stable UUID tie breaker."""

import sqlalchemy as sa
from alembic import op

revision = "0049_ticket_order"
down_revision = "0048_assignment_refusal"


def upgrade() -> None:
    op.create_index("ix_ticket_order", "ticket", [sa.text("created_at DESC"), "id"])


def downgrade() -> None:
    op.drop_index("ix_ticket_order", table_name="ticket")
