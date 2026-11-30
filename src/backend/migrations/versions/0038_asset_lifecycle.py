"""Persist asset issue metadata and reasoned state transitions."""

import sqlalchemy as sa
from alembic import op

revision = "0038_asset_lifecycle"
down_revision = "0037_asset_metadata"


def upgrade() -> None:
    op.drop_constraint("ck_inventory_setup_state", "inventory_asset", type_="check")
    op.create_check_constraint(
        "ck_inventory_setup_state",
        "inventory_asset",
        "state IN ('In Stock', 'In Use', 'Under Repair', 'Retired')",
    )
    op.add_column("asset_assignment", sa.Column("issued_by", sa.Uuid()))
    op.add_column("asset_assignment", sa.Column("department_at_issue_id", sa.Uuid()))
    op.add_column("asset_assignment", sa.Column("notes", sa.String(1000)))
    op.create_foreign_key(
        "fk_assignment_issuer",
        "asset_assignment",
        "auth_account",
        ["issued_by"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_assignment_department",
        "asset_assignment",
        "org_department",
        ["department_at_issue_id"],
        ["id"],
    )
    op.create_table(
        "asset_transition_reason",
        sa.Column(
            "asset_id", sa.Uuid(), sa.ForeignKey("inventory_asset.id"), primary_key=True
        ),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("reason", sa.String(500), nullable=False),
    )


def downgrade() -> None:
    op.drop_constraint("ck_inventory_setup_state", "inventory_asset", type_="check")
    op.create_check_constraint(
        "ck_inventory_setup_state",
        "inventory_asset",
        "state IN ('In Stock', 'Under Repair', 'Retired')",
    )
    op.drop_table("asset_transition_reason")
    op.drop_constraint(
        "fk_assignment_department", "asset_assignment", type_="foreignkey"
    )
    op.drop_constraint("fk_assignment_issuer", "asset_assignment", type_="foreignkey")
    for column in ("notes", "department_at_issue_id", "issued_by"):
        op.drop_column("asset_assignment", column)
