"""Store deduplicated jobs and each user's matching and triage state."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f30d4e81a7c2"
down_revision = "8ab7d2d5bc46"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("external_job_id", sa.String(255), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("budget_min", sa.Numeric(14, 2)),
        sa.Column("budget_max", sa.Numeric(14, 2)),
        sa.Column("budget_currency", sa.String(3)),
        sa.Column("budget_kind", sa.String(8)),
        sa.UniqueConstraint("source", "external_job_id"),
    )
    op.create_index("ix_jobs_id", "jobs", ["id"], unique=True)

    op.create_table(
        "job_matches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("score", sa.BigInteger(), nullable=False),
        sa.Column("matched_keywords", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="new"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("user_id", "job_id"),
        sa.CheckConstraint(
            "status IN ('new', 'saved', 'ignored')", name="ck_job_matches_status"
        ),
    )
    op.create_index("ix_job_matches_id", "job_matches", ["id"], unique=True)
    op.create_index("ix_job_matches_user_status", "job_matches", ["user_id", "status"])
    op.create_index("ix_job_matches_job_id", "job_matches", ["job_id"])


def downgrade() -> None:
    op.drop_table("job_matches")
    op.drop_table("jobs")
