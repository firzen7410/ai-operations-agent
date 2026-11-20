from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

from backend.app.schemas.analytics import InventoryProduct, PeriodTotals, RankedProduct
from backend.app.schemas.anomaly import AnomalyKind
from backend.app.schemas.common import Pagination, UtcTimestamp

ReportStatus = Literal["pending", "completed", "summary_failed"]


class ReportFilters(Pagination):
    model_config = ConfigDict(extra="forbid")
    status: ReportStatus | None = None
    start: date | None = None
    end: date | None = None

    @model_validator(mode="after")
    def check_range(self):
        if self.start and self.end and self.start >= self.end:
            raise ValueError("start must be earlier than end")
        return self


class DailySales(BaseModel):
    day: date
    units_sold: int
    revenue: Decimal


class ReportAnomaly(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    sku: str
    product_name: str
    kind: AnomalyKind
    severity: Literal["medium", "high"]
    detected_at: UtcTimestamp


class WeekComparison(BaseModel):
    revenue_pct: Decimal | None
    units_pct: Decimal | None
    orders_pct: Decimal | None


class WeeklyMetrics(BaseModel):
    current: PeriodTotals
    previous: PeriodTotals
    comparison: WeekComparison
    daily: list[DailySales]
    best_sellers: list[RankedProduct]
    low_stock: list[InventoryProduct]
    inventory_as_of: UtcTimestamp
    anomaly_count: int
    anomalies: list[ReportAnomaly]


class ReportSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    report_type: Literal["weekly"]
    period_start: date
    period_end: date
    status: ReportStatus
    created_at: UtcTimestamp
    generated_at: UtcTimestamp | None


class ReportRead(ReportSummary):
    metrics: WeeklyMetrics
    ai_summary: str | None
    provider: str | None
    model: str | None
    error_message: str | None
