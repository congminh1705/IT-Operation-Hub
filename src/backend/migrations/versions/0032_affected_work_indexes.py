"""Support affected-work selection by account and team."""

import sqlalchemy as sa
from alembic import op

revision = "0032_affected_work_indexes"
down_revision = "0031_exception_decision"


def upgrade() -> None:
    active_work = sa.text("status NOT IN ('Done', 'Cancelled')")
    op.create_index(
        "ix_work_task_affected_assignee",
        "work_task",
        ["assignee_id"],
        postgresql_where=active_work,
    )
    op.create_index(
        "ix_work_task_affected_team",
        "work_task",
        ["team_id"],
        postgresql_where=active_work,
    )


def downgrade() -> None:
    op.drop_index("ix_work_task_affected_team", table_name="work_task")
    op.drop_index("ix_work_task_affected_assignee", table_name="work_task")
