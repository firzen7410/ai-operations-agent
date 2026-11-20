"""Add human review outcomes to stock adjustment proposals."""

import sqlalchemy as sa
from alembic import op

revision = "0004_stock_adjustment_review"
down_revision = "0003_stock_adjustment"
branch_labels = None
depends_on = None

TABLE = "stock_adjustment_proposals"
STATUS_CONSTRAINT = "ck_stock_proposals_status"
REVIEWED_CONSTRAINT = "ck_stock_proposals_reviewed_at"
PENDING_ONLY = "status = 'pending'"
REVIEW_STATUSES = "status IN ('pending', 'applied', 'rejected', 'conflict')"
REVIEWED_AT_RULE = (
    "(status = 'pending' AND reviewed_at IS NULL) OR "
    "(status <> 'pending' AND reviewed_at IS NOT NULL)"
)


def sqlite_offline_table() -> sa.Table | None:
    context = op.get_context()
    if context.dialect.name != "sqlite" or not context.as_sql:
        return None

    # Batch mode needs the previous table definition when it cannot reflect it.
    return sa.Table(
        TABLE,
        sa.MetaData(),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id", sa.Integer(),
            sa.ForeignKey("products.id", name="fk_stock_proposals_product_id", ondelete="SET NULL"),
        ),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("current_stock", sa.Integer(), nullable=False),
        sa.Column("target_stock", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("current_stock >= 0", name="ck_stock_proposals_current_nonnegative"),
        sa.CheckConstraint("target_stock >= 0", name="ck_stock_proposals_target_nonnegative"),
        sa.CheckConstraint("target_stock <> current_stock", name="ck_stock_proposals_changes_stock"),
        sa.CheckConstraint(PENDING_ONLY, name=STATUS_CONSTRAINT),
        sa.Index("ix_stock_adjustment_proposals_run_id", "run_id"),
        sa.Index("ix_stock_adjustment_proposals_product_id", "product_id"),
    )


def upgrade() -> None:
    with op.batch_alter_table(TABLE, copy_from=sqlite_offline_table()) as batch:
        batch.drop_constraint(STATUS_CONSTRAINT, type_="check")
        batch.add_column(sa.Column("reviewed_at", sa.DateTime(), nullable=True))
        batch.create_check_constraint(STATUS_CONSTRAINT, REVIEW_STATUSES)
        batch.create_check_constraint(REVIEWED_CONSTRAINT, REVIEWED_AT_RULE)


def downgrade() -> None:
    if op.get_context().as_sql:
        raise RuntimeError("An online connection is needed to check for reviewed proposals.")

    table = sa.table(TABLE, sa.column("status"))
    reviewed = sa.select(sa.exists().where(table.c.status != "pending"))
    if op.get_bind().scalar(reviewed):
        raise RuntimeError("Cannot downgrade while reviewed stock adjustment proposals exist.")

    with op.batch_alter_table(TABLE) as batch:
        batch.drop_constraint(REVIEWED_CONSTRAINT, type_="check")
        batch.drop_constraint(STATUS_CONSTRAINT, type_="check")
        batch.drop_column("reviewed_at")
        batch.create_check_constraint(STATUS_CONSTRAINT, PENDING_ONLY)
