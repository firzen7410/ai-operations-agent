from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, Query, Request, status

from backend.app.agent.orchestrator import get_run, run_agent
from backend.app.agent.tools import ToolRegistry
from backend.app.db import DbSession
from backend.app.models import AgentRun
from backend.app.schemas.agent import AgentRequest, AgentRunFilters, AgentRunRead, AgentRunSummary, AgentToolRead
from backend.app.schemas.common import Page
from backend.app.services.agent_history import list_runs
from backend.app.services.llm import LlmProvider, build_provider

router = APIRouter(prefix="/agent", tags=["Agent"])


def get_provider(request: Request) -> LlmProvider:
    settings = request.app.state.settings
    client: httpx.Client = request.app.state.llm_client
    return build_provider(settings, client)


@router.get("/tools", response_model=list[AgentToolRead])
def list_tools() -> list[dict[str, str]]:
    return ToolRegistry().catalog()


@router.post("/runs", status_code=status.HTTP_201_CREATED, response_model=AgentRunRead)
def create_run(
    payload: AgentRequest, session: DbSession, provider: Annotated[LlmProvider, Depends(get_provider)]
) -> AgentRun:
    return run_agent(session, payload.message, provider)


@router.get("/runs", response_model=Page[AgentRunSummary])
def read_runs(filters: Annotated[AgentRunFilters, Query()], session: DbSession):
    return list_runs(session, filters)


@router.get("/runs/{run_id}", response_model=AgentRunRead)
def read_run(run_id: UUID, session: DbSession) -> AgentRun:
    return get_run(session, run_id)
