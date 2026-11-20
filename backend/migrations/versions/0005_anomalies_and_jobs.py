"""Persist scheduled jobs and operational anomalies."""

import sqlalchemy as sa
from alembic import op

revision = "0005_anomalies_and_jobs"
down_revision = "0004_stock_adjustment_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "background_jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("period", sa.Date, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("claim_token", sa.Uuid),
        sa.Column("lease_until", sa.DateTime),
        sa.Column("next_attempt_at", sa.DateTime),
        sa.Column("error_message", sa.Text),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("kind", "period", name="uq_background_job_period"),
    )
    op.create_table(
        "anomaly_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey(
            "products.id", ondelete="SET NULL", name="fk_anomaly_events_product_id",
        )),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("severity", sa.String(12), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("evidence", sa.JSON, nullable=False),
        sa.Column("evidence_key", sa.String(64), nullable=False),
        sa.Column("rule", sa.Text, nullable=False),
        sa.Column("ai_summary", sa.Text),
        sa.Column("ai_status", sa.String(16), nullable=False),
        sa.Column("ai_attempts", sa.Integer, nullable=False),
        sa.Column("detected_at", sa.DateTime, nullable=False),
        sa.Column("last_seen_on", sa.Date, nullable=False),
        sa.Column("resolved_at", sa.DateTime),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')", name="ck_anomaly_events_status",
        ),
    )
    active = sa.text("resolved_at IS NULL")
    op.create_index(
        "uq_anomaly_active_product_kind", "anomaly_events", ["product_id", "kind"],
        unique=True, sqlite_where=active, postgresql_where=active,
    )
    op.create_index("ix_anomaly_events_detected_at", "anomaly_events", ["detected_at"])
    op.create_index(
        "ix_anomaly_events_status_detected_at", "anomaly_events", ["status", "detected_at"],
    )


def downgrade() -> None:
    op.drop_table("anomaly_events")
    op.drop_table("background_jobs")
