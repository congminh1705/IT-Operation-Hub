"""Persist a bounded refusal fact per automation assignment intent."""

import sqlalchemy as sa
from alembic import op

revision = "0048_assignment_refusal"
down_revision = "0047_task_actions"


def upgrade() -> None:
    op.create_table(
        "automation_assignment_refusal",
        sa.Column("intent_id", sa.Uuid(), primary_key=True),
        sa.Column("source_event_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_automation_assignment_refusal_recorded_at",
        "automation_assignment_refusal",
        ["recorded_at"],
    )


def downgrade() -> None:
    op.drop_table("automation_assignment_refusal")
