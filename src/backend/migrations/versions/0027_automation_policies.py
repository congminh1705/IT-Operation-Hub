"""Persist disabled-by-default workflow policies."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0027_automation_policies"
down_revision = "0026_workflow_templates"


def upgrade() -> None:
    op.create_table(
        "automation_policy",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workflow_version_id",
            sa.Uuid(),
            sa.ForeignKey("workflow_template_version.id"),
            nullable=False,
        ),
        sa.Column(
            "grantor_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scope", JSONB(), nullable=False),
        sa.CheckConstraint("starts_at < expires_at"),
    )
    op.create_table(
        "automation_policy_effect",
        sa.Column(
            "policy_id",
            sa.Uuid(),
            sa.ForeignKey("automation_policy.id"),
            primary_key=True,
        ),
        sa.Column("intent_id", sa.Uuid(), primary_key=True),
        sa.Column("allowance", sa.String(), nullable=False),
        sa.Column("task_id", sa.Uuid()),
        sa.Column("recipient_id", sa.Uuid()),
        sa.Column("committed_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("automation_policy_effect")
    op.drop_table("automation_policy")
