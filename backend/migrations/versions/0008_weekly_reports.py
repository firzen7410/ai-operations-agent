"""Store weekly operations report snapshots and summaries."""

import sqlalchemy as sa
from alembic import op

revision = "0008_weekly_reports"
down_revision = "0007_agent_trace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weekly_reports",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("report_type", sa.String(16), nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("metrics", sa.JSON, nullable=False),
        sa.Column("ai_summary", sa.Text),
        sa.Column("provider", sa.String(32)),
        sa.Column("model", sa.String(128)),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("generated_at", sa.DateTime),
        sa.Column("error_message", sa.Text),
        sa.UniqueConstraint("report_type", "period_start", "period_end", name="uq_weekly_reports_period"),
        sa.CheckConstraint("period_start < period_end", name="ck_weekly_reports_period"),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'summary_failed')", name="ck_weekly_reports_status",
        ),
    )
    op.create_index("ix_weekly_reports_period_start", "weekly_reports", ["period_start"])


def downgrade() -> None:
    op.drop_table("weekly_reports")
