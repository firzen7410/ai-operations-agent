"""Add product categories, fulfillment types and order availability."""

import sqlalchemy as sa
from alembic import op

revision = "0010_product_management"
down_revision = "0009_account_access"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_categories",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.UniqueConstraint("name", name="uq_product_categories_name"),
    )
    # Add constraints inline so SQLite can alter products without rebuilding the
    # table referenced by order items and other historical records.
    op.execute(
        "ALTER TABLE products ADD COLUMN category_id INTEGER "
        "CONSTRAINT fk_products_category_id REFERENCES product_categories (id)"
    )
    op.execute(
        "ALTER TABLE products ADD COLUMN fulfillment_type VARCHAR(16) NOT NULL DEFAULT 'procurement' "
        "CONSTRAINT ck_products_fulfillment_type CHECK (fulfillment_type IN ('procurement', 'in_stock'))"
    )
    op.add_column("products", sa.Column("accepts_orders", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("ix_products_category_id", "products", ["category_id"])


def downgrade() -> None:
    op.drop_index("ix_products_category_id", table_name="products")
    op.drop_column("products", "accepts_orders")
    op.drop_column("products", "fulfillment_type")
    op.drop_column("products", "category_id")
    op.drop_table("product_categories")
