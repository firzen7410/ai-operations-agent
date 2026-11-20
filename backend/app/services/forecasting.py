from collections.abc import Sequence
from datetime import UTC, date, timedelta
from fractions import Fraction
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import ForecastRun, Order, OrderItem, OrderStatus, Product
from backend.app.schemas.analytics import SalesSeriesFilters
from backend.app.schemas.forecast import (
    DailyUnits, ForecastRequest, ForecastResult, ForecastScore, RestockAdvice,
)
from backend.app.services.analytics import TAIPEI, get_sales_series, taipei_midnight, taipei_today
from backend.app.services.errors import NotFoundError

WINDOW = 14
MAX_HISTORY = 90
HORIZONS = (7, 14, 30)


def average(values: Sequence[int]) -> Fraction:
    return Fraction(sum(values[-WINDOW:]), WINDOW)


def weighted_average(values: Sequence[int]) -> Fraction:
    return Fraction(sum(weight * value for weight, value in enumerate(values[-WINDOW:], 1)), 105)


def exponential_smoothing(values: Sequence[int]) -> float:
    level = float(values[0])
    for value in values[1:]:
        level = 0.25 * value + 0.75 * level
    return level


def evaluate(values: list[int]) -> list[ForecastScore]:
    scores = []
    for horizon in HORIZONS:
        # Each origin predicts the full horizon with data strictly before the origin.
        origins = range(WINDOW, len(values) - horizon + 1, 7)
        if len(origins) < 2:
            continue
        for name, model in (
            ("moving_average_14", average), ("weighted_average_14", weighted_average),
            ("exponential_smoothing", exponential_smoothing),
        ):
            total_error, total_actual = 0.0, 0
            for origin in origins:
                estimate = float(model(values[:origin]))
                target = values[origin:origin + horizon]
                total_error += sum(abs(value - estimate) for value in target)
                total_actual += sum(target)
            scores.append(ForecastScore(
                model=name, horizon=horizon, origins=len(origins),
                mae=round(total_error / (len(origins) * horizon), 4),
                wape=round(100 * total_error / total_actual, 2) if total_actual else None,
            ))
    return scores


def calculate_restock(
    daily_demand: Fraction, start: date, stock: int, lead_days: int, safety_stock: int,
    inbound_units: int | None = None,
) -> RestockAdvice:
    lead_demand = daily_demand * lead_days
    cover = stock / daily_demand if daily_demand else None
    # Report the first day when forecast consumption would exhaust the available stock.
    days_until_empty = 0 if stock == 0 else ceil(cover) - 1 if cover is not None else None
    stockout_on = (
        start + timedelta(days=days_until_empty)
        if days_until_empty is not None and days_until_empty <= (date.max - start).days
        else None
    )
    return RestockAdvice(
        stock=stock, lead_days=lead_days, safety_stock=safety_stock, inbound_units=inbound_units,
        lead_demand=round(float(lead_demand), 2),
        cover_days=round(float(cover), 2) if cover is not None else None,
        stockout_on=stockout_on,
        recommended_quantity=max(0, ceil(lead_demand) + safety_stock - stock - (inbound_units or 0)),
    )


def forecast(
    history: list[DailyUnits], start: date, stock: int, settings: ForecastRequest,
) -> ForecastResult:
    warnings = ["缺貨歷史、季節性與在途數量未納入估算。"]
    if len(history) < WINDOW:
        warnings.insert(0, "完整歷史少於 14 天，暫無足夠資料產生預測或補貨建議。")
        return ForecastResult(history=history, forecast=[], forecast_demand=None, restock=None,
                              scores=[], warnings=warnings)
    quantities = [int(point.units) for point in history]
    daily_demand = average(quantities)
    if not daily_demand:
        warnings.append("最近 14 天無銷量，預測為零。")
    elif max(quantities[-WINDOW:]) >= 3 * daily_demand:
        warnings.append("近期銷量波動較大，請搭配回測誤差判讀。")
    scores = evaluate(quantities)
    if not any(score.horizon == settings.horizon for score in scores):
        warnings.append("此預測期間的回測樣本不足。")
    return ForecastResult(
        history=history,
        forecast=[
            DailyUnits(day=start + timedelta(days=index), units=round(float(daily_demand), 4))
            for index in range(settings.horizon)
        ],
        forecast_demand=round(float(daily_demand * settings.horizon), 2),
        restock=calculate_restock(daily_demand, start, stock, settings.lead_days, settings.safety_stock),
        scores=scores, warnings=warnings,
    )


def create_forecast(session: Session, settings: ForecastRequest) -> ForecastRun:
    product = session.get(Product, settings.product_id)
    if product is None:
        raise NotFoundError("Product not found")

    end = taipei_today()
    first_sale = session.scalar(
        select(func.min(Order.ordered_at)).join(OrderItem)
        .where(OrderItem.product_id == product.id, Order.status == OrderStatus.COMPLETED,
               Order.ordered_at < taipei_midnight(end).replace(tzinfo=None))
    )
    # Seed and imported sales may predate the timestamp at which the product was entered.
    observed_since = min(product.created_at, first_sale) if first_sale else product.created_at
    observed_on = observed_since.replace(tzinfo=UTC).astimezone(TAIPEI).date()
    start = max(observed_on, end - timedelta(days=MAX_HISTORY))
    history = []
    if start < end:
        series = get_sales_series(session, SalesSeriesFilters(
            start=taipei_midnight(start), end=taipei_midnight(end), product_id=product.id,
        ))
        history = [
            DailyUnits(day=bucket.bucket_start.astimezone(TAIPEI).date(), units=bucket.units_sold)
            for bucket in series.buckets
        ]
    result = forecast(history, end, product.stock, settings)
    run = ForecastRun(
        product_id=product.id, sku=product.sku, product_name=product.name, horizon=settings.horizon,
        forecast_start=end, result=result.model_dump(mode="json"),
    )
    session.add(run)
    session.commit()
    return run
