"""Keep reviewed task identities across effective plan versions."""

import sqlalchemy as sa
from alembic import op

revision = "0025_plan_carryover"
down_revision = "0024_work_access_holds"


def upgrade() -> None:
    op.create_table(
        "work_plan_carryover",
        sa.Column(
            "plan_version_id",
            sa.Uuid(),
            sa.ForeignKey("work_plan_version.id"),
            primary_key=True,
        ),
        sa.Column(
            "task_id", sa.Uuid(), sa.ForeignKey("work_task.id"), primary_key=True
        ),
        sa.Column("reviewed_task_version", sa.Integer(), nullable=False),
        sa.Column(
            "reviewed_by", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("work_plan_carryover")
