"""Persist exception proposal evidence separately from execution."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0030_exception_proposals"
down_revision = "0029_outbox_recovery"


def upgrade() -> None:
    op.create_table(
        "exception_proposal",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("ticket.id"), nullable=False),
        sa.Column("snapshot", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("decision_status", sa.String(20), nullable=False),
        sa.Column("execution_status", sa.String(20), nullable=False),
        sa.CheckConstraint(
            "expires_at > created_at", name="ck_exception_proposal_lifetime"
        ),
        sa.CheckConstraint(
            "decision_status IN ('Pending','Approved','Rejected','Expired','Superseded')",
            name="ck_exception_proposal_decision",
        ),
        sa.CheckConstraint(
            "execution_status IN ('Pending','Running','Succeeded','Failed','Conflict')",
            name="ck_exception_proposal_execution",
        ),
    )
    op.create_index(
        "ix_exception_proposal_ticket_id", "exception_proposal", ["ticket_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_exception_proposal_ticket_id", table_name="exception_proposal")
    op.drop_table("exception_proposal")
