"""Add accounts, login credentials and administrator grant history."""

import sqlalchemy as sa
from alembic import op

revision = "0009_account_access"
down_revision = "0008_weekly_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("role", sa.String(8), nullable=False, server_default="customer"),
        sa.CheckConstraint("role IN ('customer', 'admin')", name="ck_accounts_role"),
    )
    for table, key in (("account_sessions", "token_hash"), ("dev_login_codes", "code_hash")):
        op.create_table(
            table,
            sa.Column(key, sa.String(64), primary_key=True),
            sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("role", sa.String(8), nullable=False),
            sa.Column("expires_at", sa.DateTime, nullable=False),
        )
        op.create_index(f"ix_{table}_expires_at", table, ["expires_at"])

    op.create_table(
        "admin_grant_audit",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("operator", sa.String(200), nullable=False),
        sa.Column("account_id", sa.Integer, nullable=False),
        sa.Column("result", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.CheckConstraint(
            "result IN ('granted', 'already_admin', 'account_not_found')",
            name="ck_admin_grant_audit_result",
        ),
    )


def downgrade() -> None:
    op.drop_table("admin_grant_audit")
    op.drop_table("dev_login_codes")
    op.drop_table("account_sessions")
    op.drop_table("accounts")
