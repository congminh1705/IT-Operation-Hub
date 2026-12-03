"""Journal staged files and their ticket or comment ownership."""

import sqlalchemy as sa
from alembic import op

revision = "0041_ticket_attachment"
down_revision = "0040_notifications"


def upgrade() -> None:
    op.create_table(
        "ticket_attachment",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("ticket.id")),
        sa.Column("comment_id", sa.Uuid(), sa.ForeignKey("ticket_comment.id")),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("media_type", sa.String(32), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ticket_attachment_batch_id", "ticket_attachment", ["batch_id"])
    op.create_index(
        "ix_ticket_attachment_ticket_id", "ticket_attachment", ["ticket_id"]
    )


def downgrade() -> None:
    op.drop_table("ticket_attachment")
