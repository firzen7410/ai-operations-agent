"""Create pending stock adjustment proposals."""

import sqlalchemy as sa
from alembic import op

revision = "0003_stock_adjustment"
down_revision = "0002_agent_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stock_adjustment_proposals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("current_stock", sa.Integer(), nullable=False),
        sa.Column("target_stock", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("status = 'pending'", name="ck_stock_proposals_status"),
        sa.CheckConstraint("current_stock >= 0", name="ck_stock_proposals_current_nonnegative"),
        sa.CheckConstraint("target_stock >= 0", name="ck_stock_proposals_target_nonnegative"),
        sa.CheckConstraint("target_stock <> current_stock", name="ck_stock_proposals_changes_stock"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], name="fk_stock_proposals_product_id", ondelete="SET NULL"
        ),
    )
    op.create_index("ix_stock_adjustment_proposals_run_id", "stock_adjustment_proposals", ["run_id"])
    op.create_index(
        "ix_stock_adjustment_proposals_product_id", "stock_adjustment_proposals", ["product_id"]
    )


def downgrade() -> None:
    op.drop_table("stock_adjustment_proposals")
