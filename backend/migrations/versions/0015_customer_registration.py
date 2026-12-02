"""Add customer credentials and identity information."""

import sqlalchemy as sa
from alembic import op

revision = "0015_customer_registration"
down_revision = "0014_order_fulfillment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_profiles",
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.String(128), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("national_id", sa.String(10), nullable=False),
        sa.Column("birth_date", sa.Date(), nullable=False),
        sa.UniqueConstraint("email", name="uq_customer_profiles_email"),
    )


def downgrade() -> None:
    op.drop_table("customer_profiles")
