"""Store sourced workflow template versions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0026_workflow_templates"
down_revision = "0025_plan_carryover"


def upgrade() -> None:
    op.create_table(
        "workflow_template",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
    )
    op.create_table(
        "workflow_template_version",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "template_id",
            sa.Uuid(),
            sa.ForeignKey("workflow_template.id"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", JSONB(), nullable=False),
        sa.Column(
            "verified_by", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("auth_account.id")),
        sa.UniqueConstraint("template_id", "version"),
    )
    op.add_column("work_plan_version", sa.Column("workflow_version_id", sa.Uuid()))
    op.create_foreign_key(
        "fk_plan_workflow_version",
        "work_plan_version",
        "workflow_template_version",
        ["workflow_version_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_plan_workflow_version", "work_plan_version", type_="foreignkey"
    )
    op.drop_column("work_plan_version", "workflow_version_id")
    op.drop_table("workflow_template_version")
    op.drop_table("workflow_template")
