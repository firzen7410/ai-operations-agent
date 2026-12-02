"""Remove retired operations features and their stored data."""

from importlib import import_module

from alembic import op

revision = "0013_remove_operations"
down_revision = "0012_shop_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("weekly_reports")
    op.drop_table("forecast_runs")
    op.drop_table("anomaly_events")
    op.drop_table("background_jobs")
    op.drop_table("stock_adjustment_proposals")
    op.drop_table("tool_executions")
    op.drop_table("agent_runs")


def downgrade() -> None:
    # Restore the schema expected by older revisions. Dropped data cannot be recovered.
    for migration in (
        "0002_agent_audit",
        "0003_stock_adjustment",
        "0004_stock_adjustment_review",
        "0005_anomalies_and_jobs",
        "0006_forecast_runs",
        "0007_agent_trace",
        "0008_weekly_reports",
    ):
        import_module(f"backend.migrations.versions.{migration}").upgrade()
