from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, JsonValue, StringConstraints, field_validator, model_validator

from backend.app.agent.audit import redact
from backend.app.models import AgentRunStatus, ToolExecutionStatus
from backend.app.schemas.common import InputTimestamp, Pagination, UtcTimestamp, validate_date_range
from backend.app.services.llm import TokenUsage


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class AgentToolRead(BaseModel):
    name: str
    label: str
    description: str


class ToolExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tool_name: str
    arguments: dict[str, JsonValue] | None
    result: dict[str, JsonValue] | None
    status: ToolExecutionStatus
    error_message: str | None
    created_at: UtcTimestamp
    duration_ms: int | None

    @field_validator("tool_name", "arguments", "result", "error_message", mode="before")
    @classmethod
    def redact_legacy_trace(cls, value):
        return redact(value)


class TokenRound(TokenUsage):
    round: int


class RunTokenUsage(BaseModel):
    totals: TokenUsage
    rounds: list[TokenRound]
    complete: bool | None = None


class AgentRunFilters(Pagination):
    model_config = ConfigDict(extra="forbid")
    status: AgentRunStatus | None = None
    provider: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,31}$")] | None = None
    tool_name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")] | None = None
    start: InputTimestamp | None = None
    end: InputTimestamp | None = None

    @model_validator(mode="after")
    def check_range(self):
        validate_date_range(self.start, self.end)
        return self


class AgentRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_message: str
    status: AgentRunStatus
    created_at: UtcTimestamp
    completed_at: UtcTimestamp | None
    provider: str | None
    model: str | None
    token_usage: RunTokenUsage | None

    @field_validator("user_message", "provider", "model", mode="before")
    @classmethod
    def redact_legacy_message(cls, value):
        return redact(value)


class AgentRunRead(AgentRunSummary):
    response: str | None
    error_message: str | None
    tool_executions: list[ToolExecutionRead]

    @field_validator("response", "error_message", mode="before")
    @classmethod
    def redact_legacy_response(cls, value):
        return redact(value)
