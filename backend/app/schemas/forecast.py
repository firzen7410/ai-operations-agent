from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.common import Pagination, PositiveId, UtcTimestamp

Horizon = Literal[7, 14, 30]


class ForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: PositiveId
    horizon: Horizon = 7
    lead_days: int = Field(default=7, ge=1, le=90)
    safety_stock: int = Field(default=5, ge=0, le=1_000_000)


class RestockPriorityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lead_days: int = Field(default=7, strict=True, ge=1, le=90)
    safety_stock: int = Field(default=5, strict=True, ge=0, le=1_000_000)
    limit: int = Field(default=3, strict=True, ge=1, le=10)


class RestockProduct(BaseModel):
    product_id: int
    sku: str
    name: str
    stock: int


class RestockPriorityItem(RestockProduct):
    recent_units: int
    stockout_on: date | None
    stockout_before_arrival: bool
    lead_shortfall: int
    recommended_quantity: int


class InsufficientRestockHistory(RestockProduct):
    observed_days: int


class RestockPriorityResult(BaseModel):
    as_of: date
    history_start: date
    arrival_on: date
    lead_days: int
    safety_stock: int
    evaluated_count: int
    total: int
    no_recent_sales_count: int
    insufficient_history_count: int
    items: list[RestockPriorityItem]
    insufficient_history: list[InsufficientRestockHistory]


class ForecastFilters(Pagination):
    model_config = ConfigDict(extra="forbid")
    product_id: PositiveId | None = None


class DailyUnits(BaseModel):
    day: date
    units: int | float


class ForecastScore(BaseModel):
    model: str
    horizon: Horizon
    origins: int
    mae: float
    wape: float | None


class RestockAdvice(BaseModel):
    stock: int
    lead_days: int
    safety_stock: int
    inbound_units: int | None = None
    lead_demand: float
    cover_days: float | None
    stockout_on: date | None
    recommended_quantity: int


class ForecastResult(BaseModel):
    model: Literal["moving_average_14"] = "moving_average_14"
    history: list[DailyUnits]
    forecast: list[DailyUnits]
    forecast_demand: float | None
    restock: RestockAdvice | None
    scores: list[ForecastScore]
    warnings: list[str]


class ForecastSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    product_id: int | None
    sku: str
    product_name: str
    horizon: Horizon
    forecast_start: date
    created_at: UtcTimestamp


class ForecastRead(ForecastSummary):
    result: ForecastResult
