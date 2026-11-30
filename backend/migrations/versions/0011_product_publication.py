"""Add product drafts, publication state and images."""

import sqlalchemy as sa
from alembic import op

revision = "0011_product_publication"
down_revision = "0010_product_management"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE products ADD COLUMN publication_status VARCHAR(9) NOT NULL DEFAULT 'draft' "
        "CONSTRAINT ck_products_publication_status CHECK (publication_status IN ('draft', 'published'))"
    )
    op.create_table(
        "product_images",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("product_id", "sort_order", name="uq_product_images_sort_order"),
    )


def downgrade() -> None:
    op.drop_table("product_images")
    op.drop_column("products", "publication_status")
