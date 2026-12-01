"""Add customer ownership and checkout idempotency to orders."""

import sqlalchemy as sa
from alembic import op

revision = "0012_shop_orders"
down_revision = "0011_product_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # An inline nullable reference avoids rebuilding the order table on SQLite.
    op.execute(
        "ALTER TABLE orders ADD COLUMN customer_id INTEGER "
        "CONSTRAINT fk_orders_customer_id REFERENCES accounts (id)"
    )
    op.add_column("orders", sa.Column("checkout_key", sa.Uuid(), nullable=True))
    op.create_index("uq_orders_customer_checkout_key", "orders", ["customer_id", "checkout_key"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_orders_customer_checkout_key", table_name="orders")
    op.drop_column("orders", "checkout_key")
    op.drop_column("orders", "customer_id")
