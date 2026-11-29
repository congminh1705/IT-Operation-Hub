"""Persist provider quota windows and uniquely fenced call attempts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0036_provider_quota"
down_revision = "0035_planning_inventory"


def upgrade() -> None:
    op.create_table(
        "provider_quota_window",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_scope", sa.Uuid(), nullable=False, index=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_free", sa.Boolean(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("model_ids", JSONB(), nullable=False),
        sa.Column("request_limit", sa.Integer(), nullable=False),
        sa.Column("token_limit", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint(
            "account_scope", "starts_at", name="uq_provider_window_start"
        ),
        sa.CheckConstraint(
            "expires_at > starts_at AND request_limit > 0 AND token_limit > 0",
            name="ck_provider_window_bounds",
        ),
    )
    op.create_table(
        "provider_reservation",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "window_id",
            sa.Uuid(),
            sa.ForeignKey("provider_quota_window.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("intent_id", sa.Uuid(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.Column("operation", sa.String(12), nullable=False),
        sa.Column("model_id", sa.String(100), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("outcome", sa.String(16)),
        sa.Column("measured_input", sa.Integer()),
        sa.Column("measured_output", sa.Integer()),
        sa.Column("observed_model", sa.String(100)),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("cost_microusd", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("intent_id", "attempt", name="uq_provider_intent_attempt"),
        sa.CheckConstraint(
            "attempt BETWEEN 1 AND 2 AND reserved_tokens > 0",
            name="ck_provider_reservation_bounds",
        ),
        sa.CheckConstraint(
            "cost_microusd IS NULL OR cost_microusd = 0", name="ck_provider_zero_paid"
        ),
    )


def downgrade() -> None:
    op.drop_table("provider_reservation")
    op.drop_table("provider_quota_window")
