"""Track processed Gmail messages and delivered Telegram notifications."""

import sqlalchemy as sa
from alembic import op

revision = "8ab7d2d5bc46"
down_revision = "6cdaaa88c2aa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "processed_emails",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("google_account_id", sa.Integer(), nullable=False),
        sa.Column("mailbox", sa.String(320), nullable=False),
        sa.Column("message_id", sa.String(255), nullable=False),
        sa.ForeignKeyConstraint(
            ["google_account_id"], ["googleaccounts.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("google_account_id", "mailbox", "message_id"),
    )
    op.create_index("ix_processed_emails_id", "processed_emails", ["id"], unique=True)

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("external_job_id", sa.String(255), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "source", "external_job_id"),
    )
    op.create_index("ix_notifications_id", "notifications", ["id"], unique=True)


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("processed_emails")
