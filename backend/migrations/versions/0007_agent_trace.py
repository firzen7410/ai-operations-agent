"""Add model, provider, token usage and tool timings to the agent audit."""

import sqlalchemy as sa
from alembic import op

revision = "0007_agent_trace"
down_revision = "0006_forecast_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("provider", sa.String(32)))
    op.add_column("agent_runs", sa.Column("model", sa.String(128)))
    op.add_column("agent_runs", sa.Column("token_usage", sa.JSON(none_as_null=True)))
    op.add_column("tool_executions", sa.Column("duration_ms", sa.Integer))
    op.create_index("ix_agent_runs_created_at", "agent_runs", ["created_at"])
    op.create_index("ix_agent_runs_provider_created_at", "agent_runs", ["provider", "created_at"])
    op.create_index("ix_tool_executions_tool_name_run_id", "tool_executions", ["tool_name", "run_id"])


def downgrade() -> None:
    op.drop_index("ix_tool_executions_tool_name_run_id", table_name="tool_executions")
    op.drop_index("ix_agent_runs_provider_created_at", table_name="agent_runs")
    op.drop_index("ix_agent_runs_created_at", table_name="agent_runs")
    op.drop_column("tool_executions", "duration_ms")
    op.drop_column("agent_runs", "token_usage")
    op.drop_column("agent_runs", "model")
    op.drop_column("agent_runs", "provider")
