"""Record whether a product has been published."""

import sqlalchemy as sa
from alembic import op

revision = "0016_product_listing"
down_revision = "0015_customer_registration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column("has_been_published", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute("UPDATE products SET has_been_published = TRUE WHERE publication_status = 'published'")


def downgrade() -> None:
    op.drop_column("products", "has_been_published")
