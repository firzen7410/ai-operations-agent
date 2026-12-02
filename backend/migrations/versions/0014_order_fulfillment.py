"""Add procurement and shipping statuses to orders."""

from alembic import op

revision = "0014_order_fulfillment"
down_revision = "0013_remove_operations"
branch_labels = None
depends_on = None

STATUS_CONSTRAINT = "ck_orders_status"
OLD_STATUSES = "status IN ('pending', 'completed', 'cancelled')"
FULFILLMENT_STATUSES = "status IN ('pending', 'procured', 'shipped', 'completed', 'cancelled')"
ITEM_COLUMNS = "id, order_id, product_id, quantity, unit_price_cents"
ITEM_COPY = "temp.order_fulfillment_items"
ORDER_COLUMNS = "id, ordered_at, status, created_at, customer_id, checkout_key"


def replace_status_constraint(new_constraint: str) -> None:
    if op.get_context().dialect.name != "sqlite":
        op.drop_constraint(STATUS_CONSTRAINT, "orders", type_="check")
        op.create_check_constraint(STATUS_CONSTRAINT, "orders", new_constraint)
        return

    # Rebuilding orders cascades deletes to order_items when foreign keys are enabled.
    # Keep the customer reference inline for the 0012 SQLite downgrade.
    op.execute(f"CREATE TEMP TABLE {ITEM_COPY} AS SELECT {ITEM_COLUMNS} FROM order_items")
    op.execute(f"""
        CREATE TABLE orders_fulfillment (
            id INTEGER NOT NULL PRIMARY KEY,
            ordered_at DATETIME NOT NULL,
            status VARCHAR(9) NOT NULL,
            created_at DATETIME NOT NULL,
            customer_id INTEGER CONSTRAINT fk_orders_customer_id REFERENCES accounts (id),
            checkout_key CHAR(32),
            CONSTRAINT {STATUS_CONSTRAINT} CHECK ({new_constraint})
        )
    """)
    op.execute(f"INSERT INTO orders_fulfillment ({ORDER_COLUMNS}) SELECT {ORDER_COLUMNS} FROM orders")
    op.drop_table("orders")
    op.rename_table("orders_fulfillment", "orders")
    op.create_index("ix_orders_ordered_at", "orders", ["ordered_at"])
    op.create_index("ix_orders_status_ordered_at", "orders", ["status", "ordered_at"])
    op.create_index("uq_orders_customer_checkout_key", "orders", ["customer_id", "checkout_key"], unique=True)
    op.execute(
        f"INSERT INTO order_items ({ITEM_COLUMNS}) SELECT {ITEM_COLUMNS} FROM {ITEM_COPY} AS saved "
        "WHERE NOT EXISTS (SELECT 1 FROM order_items WHERE id = saved.id)"
    )
    op.execute(f"DROP TABLE {ITEM_COPY}")


def upgrade() -> None:
    replace_status_constraint(FULFILLMENT_STATUSES)


def downgrade() -> None:
    replace_status_constraint(OLD_STATUSES)
