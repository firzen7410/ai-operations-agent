from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import DateTime, and_, case, func, literal, select, union_all
from sqlalchemy.orm import Session

from backend.app.models import AnomalyEvent, Order, OrderItem, Product, utc_now
from backend.app.schemas.analytics import (
    DashboardSummary,
    Granularity,
    InventoryAnalytics,
    InventoryBucket,
    InventoryProduct,
    PeriodTotals,
    RankedProduct,
    RankingFilters,
    SalesBucket,
    SalesRankings,
    SalesSeries,
    SalesSeriesFilters,
)
from backend.app.schemas.sales import SalesFilters
from backend.app.services.sales import completed_order_conditions, product_sales_query, sales_amounts

TAIPEI = ZoneInfo("Asia/Taipei")
MAX_BUCKETS = 366
LOW_STOCK_BELOW = 10


def taipei_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, TAIPEI).astimezone(UTC)


def taipei_today() -> date:
    return utc_now().replace(tzinfo=UTC).astimezone(TAIPEI).date()


class InvalidAnalyticsRange(Exception):
    pass


def bucket_start(value: datetime, granularity: Granularity) -> datetime:
    local = value.astimezone(TAIPEI)
    if granularity == "hour":
        return local.replace(minute=0, second=0, microsecond=0).astimezone(UTC)

    local = local.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
    if granularity == "month":
        local = local.replace(day=1)
    elif granularity == "year":
        local = local.replace(month=1, day=1)
    return local.astimezone(UTC)


def next_bucket(start: datetime, granularity: Granularity) -> datetime:
    if granularity == "hour":
        return start + timedelta(hours=1)

    local = start.astimezone(TAIPEI).replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
    if granularity == "day":
        return (local + timedelta(days=1)).astimezone(UTC)
    if granularity == "month" and local.month < 12:
        return local.replace(month=local.month + 1).astimezone(UTC)
    return local.replace(year=local.year + 1, month=1).astimezone(UTC)


def sales_bucket_bounds(filters: SalesSeriesFilters) -> list[tuple[datetime, datetime]]:
    buckets = []
    try:
        start = bucket_start(filters.start, filters.granularity)
        while start < filters.end:
            if len(buckets) == MAX_BUCKETS:
                raise InvalidAnalyticsRange(
                    f"區間最多可包含 {MAX_BUCKETS} 個時間點，請縮短區間或改用較大的時間粒度。"
                )
            end = next_bucket(start, filters.granularity)
            buckets.append((start, end))
            start = end
    except (OverflowError, ValueError) as exc:
        raise InvalidAnalyticsRange("日期超出可統計範圍。") from exc
    return buckets


def get_sales_series(session: Session, filters: SalesSeriesFilters) -> SalesSeries:
    bounds = sales_bucket_bounds(filters)
    ranges = [
        select(
            literal(index).label("position"),
            literal(max(start, filters.start).replace(tzinfo=None), DateTime()).label("start_at"),
            literal(min(end, filters.end).replace(tzinfo=None), DateTime()).label("end_at"),
        )
        for index, (start, end) in enumerate(bounds)
    ]
    periods = union_all(*ranges).cte("sales_periods")
    eligible = periods.outerjoin(
        Order,
        and_(
            *completed_order_conditions(filters.start, filters.end),
            Order.ordered_at >= periods.c.start_at,
            Order.ordered_at < periods.c.end_at,
        ),
    )
    item_filter = OrderItem.order_id == Order.id
    if filters.product_id is not None:
        item_filter = and_(item_filter, OrderItem.product_id == filters.product_id)

    totals = (
        select(periods.c.position, *sales_amounts())
        .select_from(eligible.outerjoin(OrderItem, item_filter))
        .group_by(periods.c.position)
        .order_by(periods.c.position)
    )
    buckets = [
        SalesBucket(
            bucket_start=bounds[index][0],
            bucket_end=bounds[index][1],
            units_sold=int(units or 0),
            revenue=Decimal(cents or 0).scaleb(-2),
        )
        for index, units, cents in session.execute(totals)
    ]
    return SalesSeries(
        start=filters.start,
        end=filters.end,
        granularity=filters.granularity,
        units_sold=sum(bucket.units_sold for bucket in buckets),
        revenue=sum((bucket.revenue for bucket in buckets), Decimal("0.00")),
        buckets=buckets,
    )


def get_period_totals(session: Session, start: datetime, end: datetime) -> PeriodTotals:
    orders, units, cents = session.execute(
        select(func.count(func.distinct(Order.id)), *sales_amounts())
        .select_from(Order)
        .outerjoin(OrderItem)
        .where(*completed_order_conditions(start, end))
    ).one()
    return PeriodTotals(revenue=Decimal(cents or 0).scaleb(-2), units_sold=int(units or 0),
                        order_count=orders)


def get_dashboard_summary(session: Session) -> DashboardSummary:
    now = utc_now().replace(tzinfo=UTC)
    totals = get_period_totals(session, bucket_start(now, "day"), now)
    sku_count, total_stock, low_stock_count = session.execute(
        select(
            func.count(Product.id),
            func.sum(Product.stock),
            func.count(Product.id).filter(Product.stock < LOW_STOCK_BELOW),
        )
    ).one()
    return DashboardSummary(
        as_of=now,
        today_revenue=totals.revenue,
        today_units_sold=totals.units_sold,
        today_orders=totals.order_count,
        total_stock=int(total_stock or 0),
        sku_count=sku_count,
        low_stock_count=low_stock_count,
        low_stock_below=LOW_STOCK_BELOW,
        unhandled_anomaly_count=session.scalar(
            select(func.count(AnomalyEvent.id)).where(AnomalyEvent.status == "open")
        ),
    )


def get_inventory_analytics(session: Session) -> InventoryAnalytics:
    band = case(
        (Product.stock == 0, "zero"),
        (Product.stock < LOW_STOCK_BELOW, "low"),
        (Product.stock < 20, "medium"),
        else_="high",
    ).label("band")
    counts = dict(session.execute(select(band, func.count(Product.id)).group_by(band)).all())
    low_stock = session.execute(
        select(Product.id, Product.sku, Product.name, Product.stock)
        .where(Product.stock < LOW_STOCK_BELOW)
        .order_by(Product.stock, Product.id)
        .limit(5)
    )
    return InventoryAnalytics(
        low_stock_below=LOW_STOCK_BELOW,
        distribution=[
            InventoryBucket(band=key, sku_count=counts.get(key, 0))
            for key in ("zero", "low", "medium", "high")
        ],
        low_stock=[
            InventoryProduct(product_id=product_id, sku=sku, name=name, stock=stock)
            for product_id, sku, name, stock in low_stock
        ],
    )


def get_sales_rankings(session: Session, filters: RankingFilters) -> SalesRankings:
    sales = product_sales_query(SalesFilters(start=filters.start, end=filters.end)).subquery()
    units = func.coalesce(sales.c.units_sold, 0)
    revenue = func.coalesce(sales.c.revenue_cents, 0)
    base = select(Product.id, Product.sku, Product.name, Product.stock, units, revenue).outerjoin(
        sales, sales.c.id == Product.id
    )
    best = base.where(units > 0).order_by(units.desc(), Product.id).limit(filters.limit)
    slow = base.order_by(units.asc(), Product.id).limit(filters.limit)

    def read_ranking(rows) -> list[RankedProduct]:
        return [
            RankedProduct(
                product_id=product_id,
                sku=sku,
                name=name,
                stock=stock,
                units_sold=int(count),
                revenue=Decimal(cents).scaleb(-2),
            )
            for product_id, sku, name, stock, count, cents in rows
        ]

    return SalesRankings(
        start=filters.start,
        end=filters.end,
        best_sellers=read_ranking(session.execute(best)),
        slow_sellers=read_ranking(session.execute(slow)),
    )


def get_sales_growth(
    session: Session, previous_start: datetime, start: datetime, end: datetime,
    limit: int, offset: int,
) -> dict:
    previous = product_sales_query(SalesFilters(start=previous_start, end=start)).subquery()
    current = product_sales_query(SalesFilters(start=start, end=end)).subquery()
    increase = current.c.units_sold - previous.c.units_sold
    query = (
        select(current.c.id, current.c.sku, current.c.name, current.c.units_sold, previous.c.units_sold)
        .select_from(current)
        .join(previous, previous.c.id == current.c.id)
        .where(increase > 0)
    )
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    # Multiplying by a float makes the ranking use fractional division in both databases.
    page = query.order_by(
        (increase * 1.0 / previous.c.units_sold).desc(), increase.desc(), current.c.id,
    ).offset(offset).limit(limit)
    return {
        "previous_start": previous_start.isoformat(), "start": start.isoformat(), "end": end.isoformat(),
        "items": [
            {"product_id": product_id, "sku": sku, "name": name, "units_sold": units,
             "previous_units_sold": earlier, "growth_pct": f"{Decimal(units - earlier) * 100 / earlier:.2f}"}
            for product_id, sku, name, units, earlier in session.execute(page)
        ],
        "total": total, "limit": limit, "offset": offset, "zero_baselines_excluded": True,
    }
