from sqlalchemy import func, select
from sqlalchemy.orm import Session, load_only

from backend.app.models import AgentRun, ToolExecution
from backend.app.schemas.agent import AgentRunFilters, AgentRunSummary
from backend.app.schemas.common import Page


def list_runs(session: Session, filters: AgentRunFilters) -> Page[AgentRunSummary]:
    query = select(AgentRun)
    if filters.status:
        query = query.where(AgentRun.status == filters.status)
    if filters.provider:
        query = query.where(AgentRun.provider == filters.provider)
    if filters.tool_name:
        query = query.where(AgentRun.tool_executions.any(ToolExecution.tool_name == filters.tool_name))
    if filters.start:
        query = query.where(AgentRun.created_at >= filters.start.replace(tzinfo=None))
    if filters.end:
        query = query.where(AgentRun.created_at < filters.end.replace(tzinfo=None))
    total = session.scalar(select(func.count()).select_from(query.with_only_columns(AgentRun.id).subquery()))
    items = session.scalars(query.options(load_only(
        AgentRun.id, AgentRun.user_message, AgentRun.status, AgentRun.created_at,
        AgentRun.completed_at, AgentRun.provider, AgentRun.model, AgentRun.token_usage,
    )).order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(filters.limit).offset(filters.offset)).all()
    return Page[AgentRunSummary](items=items, total=total, limit=filters.limit, offset=filters.offset)
