"""Add optional purchase and warranty dates to inventory records."""

import sqlalchemy as sa
from alembic import op

revision = "0037_asset_metadata"
down_revision = "0036_provider_quota"


def upgrade() -> None:
    op.alter_column("inventory_asset", "serial", nullable=True)
    op.create_table(
        "asset_assignment",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "asset_id", sa.Uuid(), sa.ForeignKey("inventory_asset.id"), nullable=False
        ),
        sa.Column(
            "holder_id", sa.Uuid(), sa.ForeignKey("auth_account.id"), nullable=False
        ),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("returned_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_asset_assignment_asset_id", "asset_assignment", ["asset_id"])
    op.create_index("ix_asset_assignment_holder_id", "asset_assignment", ["holder_id"])
    op.create_index(
        "uq_asset_assignment_current",
        "asset_assignment",
        ["asset_id"],
        unique=True,
        postgresql_where=sa.text("returned_at IS NULL"),
    )
    op.create_table(
        "asset_ticket_link",
        sa.Column(
            "asset_id", sa.Uuid(), sa.ForeignKey("inventory_asset.id"), primary_key=True
        ),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("ticket.id"), primary_key=True),
    )
    op.add_column("inventory_asset", sa.Column("purchase_date", sa.Date()))
    op.add_column("inventory_asset", sa.Column("warranty_expiry", sa.Date()))
    op.create_check_constraint(
        "ck_inventory_asset_metadata_dates",
        "inventory_asset",
        "purchase_date <= warranty_expiry",
    )


def downgrade() -> None:
    op.alter_column("inventory_asset", "serial", nullable=False)
    op.drop_table("asset_ticket_link")
    op.drop_table("asset_assignment")
    op.drop_constraint(
        "ck_inventory_asset_metadata_dates", "inventory_asset", type_="check"
    )
    op.drop_column("inventory_asset", "warranty_expiry")
    op.drop_column("inventory_asset", "purchase_date")
