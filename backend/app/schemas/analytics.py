from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from backend.app.schemas.common import DateRange, PositiveId, UtcTimestamp

Granularity = Literal["hour", "day", "month", "year"]
StockBand = Literal["zero", "low", "medium", "high"]


class SalesSeriesFilters(DateRange):
    granularity: Granularity = "day"
    product_id: PositiveId | None = None


class SalesBucket(BaseModel):
    bucket_start: UtcTimestamp
    bucket_end: UtcTimestamp
    units_sold: int
    revenue: Decimal


class SalesSeries(DateRange):
    granularity: Granularity
    timezone: Literal["Asia/Taipei"] = "Asia/Taipei"
    units_sold: int
    revenue: Decimal
    buckets: list[SalesBucket]


class PeriodTotals(BaseModel):
    revenue: Decimal
    units_sold: int
    order_count: int


class DashboardSummary(BaseModel):
    as_of: UtcTimestamp
    timezone: Literal["Asia/Taipei"] = "Asia/Taipei"
    today_revenue: Decimal
    today_units_sold: int
    today_orders: int
    total_stock: int
    sku_count: int
    low_stock_count: int
    low_stock_below: int
    unhandled_anomaly_count: int


class InventoryProduct(BaseModel):
    product_id: int
    sku: str
    name: str
    stock: int


class InventoryBucket(BaseModel):
    band: StockBand
    sku_count: int


class InventoryAnalytics(BaseModel):
    low_stock_below: int
    distribution: list[InventoryBucket]
    low_stock: list[InventoryProduct]


class RankingFilters(DateRange):
    limit: Annotated[int, Field(ge=1, le=25)] = 5


class RankedProduct(InventoryProduct):
    units_sold: int
    revenue: Decimal


class SalesRankings(DateRange):
    best_sellers: list[RankedProduct]
    slow_sellers: list[RankedProduct]
