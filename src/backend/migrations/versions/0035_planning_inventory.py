"""Store minimum synthetic inventory and source provenance."""

import sqlalchemy as sa
from alembic import op

revision = "0035_planning_inventory"
down_revision = "0034_knowledge_sources"


def upgrade() -> None:
    op.create_table(
        "inventory_asset",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("team_id", sa.Uuid(), sa.ForeignKey("org_team.id"), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("serial", sa.String(80), nullable=False),
        sa.Column("asset_type", sa.String(80), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_ref", sa.String(80), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "recorded_by", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.UniqueConstraint("code", name="uq_inventory_asset_code"),
        sa.UniqueConstraint("serial", name="uq_inventory_asset_serial"),
        sa.CheckConstraint(
            "state IN ('In Stock', 'Under Repair', 'Retired')",
            name="ck_inventory_setup_state",
        ),
        sa.CheckConstraint(
            "version > 0 AND source_version > 0", name="ck_inventory_asset_versions"
        ),
    )
    op.create_index(
        "ix_inventory_asset_team_type", "inventory_asset", ["team_id", "asset_type"]
    )


def downgrade() -> None:
    op.drop_table("inventory_asset")
