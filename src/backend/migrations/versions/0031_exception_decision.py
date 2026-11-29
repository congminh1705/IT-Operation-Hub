"""Record the author and reason for the approval decision."""

import sqlalchemy as sa
from alembic import op

revision = "0031_exception_decision"
down_revision = "0030_exception_proposals"


def upgrade() -> None:
    op.add_column(
        "exception_proposal", sa.Column("decided_by", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        "fk_exception_decided_by",
        "exception_proposal",
        "auth_account",
        ["decided_by"],
        ["id"],
    )
    op.add_column(
        "exception_proposal",
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "exception_proposal",
        sa.Column("decision_reason", sa.String(500), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("exception_proposal", "decision_reason")
    op.drop_column("exception_proposal", "decided_at")
    op.drop_constraint(
        "fk_exception_decided_by", "exception_proposal", type_="foreignkey"
    )
    op.drop_column("exception_proposal", "decided_by")
