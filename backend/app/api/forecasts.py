from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import defer

from backend.app.db import DbSession
from backend.app.models import ForecastRun
from backend.app.schemas.common import Page
from backend.app.schemas.forecast import ForecastFilters, ForecastRead, ForecastRequest, ForecastSummary
from backend.app.services.errors import NotFoundError
from backend.app.services.forecasting import create_forecast

router = APIRouter(prefix="/forecasts", tags=["Forecasts"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ForecastRead)
def new_forecast(payload: ForecastRequest, session: DbSession):
    return create_forecast(session, payload)


@router.get("", response_model=Page[ForecastSummary])
def list_forecasts(filters: Annotated[ForecastFilters, Query()], session: DbSession):
    query = select(ForecastRun)
    if filters.product_id:
        query = query.where(ForecastRun.product_id == filters.product_id)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(query.options(defer(ForecastRun.result))
                            .order_by(ForecastRun.created_at.desc(), ForecastRun.id.desc())
                            .offset(filters.offset).limit(filters.limit)).all()
    return Page[ForecastSummary](items=items, total=total, limit=filters.limit, offset=filters.offset)


@router.get("/{run_id}", response_model=ForecastRead)
def read_forecast(run_id: UUID, session: DbSession):
    run = session.get(ForecastRun, run_id)
    if run is None:
        raise NotFoundError("Forecast run not found")
    return run
