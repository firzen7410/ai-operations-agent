from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from backend.app.db import DbSession
from backend.app.schemas.analytics import (
    DashboardSummary,
    InventoryAnalytics,
    RankingFilters,
    SalesRankings,
    SalesSeries,
    SalesSeriesFilters,
)
from backend.app.services import analytics

router = APIRouter(tags=["Analytics"])


@router.get("/analytics/sales")
def sales_series(filters: Annotated[SalesSeriesFilters, Query()], session: DbSession) -> SalesSeries:
    try:
        return analytics.get_sales_series(session, filters)
    except analytics.InvalidAnalyticsRange as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.get("/analytics/sales/rankings")
def sales_rankings(
    filters: Annotated[RankingFilters, Query()], session: DbSession
) -> SalesRankings:
    return analytics.get_sales_rankings(session, filters)


@router.get("/analytics/inventory")
def inventory_analytics(session: DbSession) -> InventoryAnalytics:
    return analytics.get_inventory_analytics(session)


@router.get("/dashboard/summary")
def dashboard_summary(session: DbSession) -> DashboardSummary:
    return analytics.get_dashboard_summary(session)
