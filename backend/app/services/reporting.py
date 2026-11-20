from datetime import date, timedelta
from decimal import Decimal
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.agent.audit import redact
from backend.app.models import AnomalyEvent, WeeklyReport, utc_now
from backend.app.schemas.analytics import RankingFilters, SalesSeriesFilters
from backend.app.schemas.report import DailySales, ReportAnomaly, WeekComparison, WeeklyMetrics
from backend.app.services.analytics import (
    TAIPEI, get_inventory_analytics, get_period_totals, get_sales_rankings,
    get_sales_series, taipei_midnight,
)
from backend.app.services.jobs import JobClaim, RetryJob
from backend.app.services.llm import LlmError, LlmProvider
from backend.app.services.narratives import explain


def previous_week_start(today: date) -> date:
    return today - timedelta(days=today.weekday() + 7)


def percent_change(current: int | Decimal, previous: int | Decimal) -> Decimal | None:
    return ((Decimal(current) - previous) * 100 / previous).quantize(Decimal("0.01")) if previous else None


def build_snapshot(session: Session, period: date) -> WeeklyMetrics:
    start = taipei_midnight(period)
    end = taipei_midnight(period + timedelta(days=7))
    previous_start = taipei_midnight(period - timedelta(days=7))
    current = get_period_totals(session, start, end)
    previous = get_period_totals(session, previous_start, start)
    series = get_sales_series(session, SalesSeriesFilters(start=start, end=end))
    inventory_as_of = utc_now()
    rankings = get_sales_rankings(session, RankingFilters(start=start, end=end))
    stock = get_inventory_analytics(session)
    event_filter = (
        AnomalyEvent.detected_at >= start.replace(tzinfo=None),
        AnomalyEvent.detected_at < end.replace(tzinfo=None),
    )
    anomaly_count = session.scalar(select(func.count(AnomalyEvent.id)).where(*event_filter))
    events = session.scalars(select(AnomalyEvent).where(*event_filter)
                            .order_by(AnomalyEvent.detected_at.desc(), AnomalyEvent.id.desc())
                            .limit(50)).all()
    return WeeklyMetrics(
        current=current, previous=previous,
        comparison=WeekComparison(
            revenue_pct=percent_change(current.revenue, previous.revenue),
            units_pct=percent_change(current.units_sold, previous.units_sold),
            orders_pct=percent_change(current.order_count, previous.order_count),
        ),
        daily=[
            DailySales(day=bucket.bucket_start.astimezone(TAIPEI).date(),
                       units_sold=bucket.units_sold, revenue=bucket.revenue)
            for bucket in series.buckets
        ],
        best_sellers=rankings.best_sellers, low_stock=stock.low_stock,
        inventory_as_of=inventory_as_of, anomaly_count=anomaly_count,
        anomalies=[ReportAnomaly.model_validate(event) for event in events],
    )


def generate_weekly_report(
    session: Session, claim: JobClaim, period: date, provider: LlmProvider,
) -> None:
    if session.get_bind().dialect.name == "postgresql":
        session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    claim.renew(session)
    end = period + timedelta(days=7)
    report = session.scalar(select(WeeklyReport).where(
        WeeklyReport.report_type == "weekly",
        WeeklyReport.period_start == period, WeeklyReport.period_end == end,
    ))
    if report is None:
        report = WeeklyReport(
            period_start=period, period_end=end, metrics=build_snapshot(session, period).model_dump(mode="json"),
        )
        session.add(report)
    session.commit()
    if report.status == "completed":
        return

    claim.renew(session)
    secret = getattr(provider, "api_key", "")
    report.provider = redact(getattr(provider, "name", None), secret)
    report.model = redact(getattr(provider, "model", None), secret)
    try:
        evidence = redact(report.metrics, secret)
        # Limit model context, while the full saved snapshot remains available to readers.
        evidence["anomalies"] = evidence["anomalies"][:10]
        report.ai_summary = redact(explain(
            provider, "概述營運週報的銷售趨勢並提出優先行動", evidence, limit=1400,
        ), secret)
        report.status, report.error_message, report.generated_at = "completed", None, utc_now()
    except LlmError:
        report.status, report.error_message = "summary_failed", "AI 摘要生成失敗。"
        session.commit()
        raise RetryJob(report.error_message) from None
    session.commit()
