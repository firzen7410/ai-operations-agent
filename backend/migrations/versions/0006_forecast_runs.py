"""Save forecasting inputs, results and evaluation."""

import sqlalchemy as sa
from alembic import op

revision = "0006_forecast_runs"
down_revision = "0005_anomalies_and_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forecast_runs",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey(
            "products.id", ondelete="SET NULL", name="fk_forecast_runs_product_id",
        )),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("horizon", sa.Integer, nullable=False),
        sa.Column("forecast_start", sa.Date, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("result", sa.JSON, nullable=False),
    )
    op.create_index("ix_forecast_runs_product_created_at", "forecast_runs", ["product_id", "created_at"])
    op.create_index("ix_forecast_runs_created_at", "forecast_runs", ["created_at"])


def downgrade() -> None:
    op.drop_table("forecast_runs")
