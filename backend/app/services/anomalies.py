import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from backend.app.agent.audit import redact
from backend.app.models import AnomalyEvent, Order, OrderItem, Product, utc_now
from backend.app.services.analytics import LOW_STOCK_BELOW, taipei_midnight
from backend.app.services.jobs import MAX_ATTEMPTS, JobClaim, RetryJob
from backend.app.services.llm import LlmError, LlmProvider
from backend.app.services.narratives import explain
from backend.app.services.sales import completed_order_conditions


@dataclass(frozen=True)
class Finding:
    kind: str
    severity: str
    rule: str
    evidence: dict[str, int | float | None]


def detect(stock: int, recent: int, previous: int) -> list[Finding]:
    growth = round((recent - previous) / previous * 100, 1) if previous else None
    window = {"recent_units": recent, "previous_units": previous, "change_pct": growth}
    findings = []
    if recent - previous >= 5 and recent * 2 >= previous * 3:
        findings.append(Finding(
            "sales_spike", "medium", "近七天至少多賣 5 件，且較前七天增加至少 50%。", window,
        ))
    if previous - recent >= 5 and recent * 2 <= previous:
        findings.append(Finding(
            "sales_drop", "medium", "近七天至少少賣 5 件，且較前七天下降至少 50%。", window,
        ))
    if stock < LOW_STOCK_BELOW:
        findings.append(Finding(
            "low_stock", "high" if stock == 0 else "medium", "當前庫存少於 10 件。", {"stock": stock},
        ))
    if recent >= 5 and recent * 4 >= previous * 5 and stock <= recent:
        findings.append(Finding(
            "stockout_risk", "high", "近期日均銷速至少增加 25%，庫存可支撐最多七天。",
            {**window, "stock": stock, "cover_days": round(stock * 7 / recent, 1)},
        ))
    return findings


def scan(session: Session, period: date, now: datetime) -> None:
    end = taipei_midnight(period)
    middle = taipei_midnight(period - timedelta(days=7))
    start = taipei_midnight(period - timedelta(days=14))
    recent_order = Order.ordered_at >= middle.replace(tzinfo=None)
    sales = session.execute(
        select(
            OrderItem.product_id,
            func.sum(case((recent_order, OrderItem.quantity), else_=0)),
            func.sum(case((~recent_order, OrderItem.quantity), else_=0)),
        )
        .join(Order)
        .where(*completed_order_conditions(start, end))
        .group_by(OrderItem.product_id)
    )
    quantities = {product_id: (recent, previous) for product_id, recent, previous in sales}
    events = {
        (event.product_id, event.kind): event
        for event in session.scalars(select(AnomalyEvent).where(AnomalyEvent.resolved_at.is_(None)))
        if event.product_id is not None
    }
    seen: set[tuple[int, str]] = set()
    for product in session.scalars(select(Product).order_by(Product.id)):
        recent, previous = quantities.get(product.id, (0, 0))
        for finding in detect(product.stock, recent, previous):
            key = product.id, finding.kind
            seen.add(key)
            signature = hashlib.sha256(
                json.dumps(finding.evidence, sort_keys=True).encode()
            ).hexdigest()
            event = events.get(key)
            if event is None:
                event = AnomalyEvent(
                    product_id=product.id, kind=finding.kind, status="open", detected_at=now,
                )
                session.add(event)
            if event.evidence_key != signature:
                event.ai_summary, event.ai_status, event.ai_attempts = None, "pending", 0
            event.sku, event.product_name = product.sku, product.name
            event.evidence, event.evidence_key = finding.evidence, signature
            event.severity, event.rule, event.last_seen_on = finding.severity, finding.rule, period

    for event in session.scalars(select(AnomalyEvent).where(
        AnomalyEvent.product_id.is_(None), AnomalyEvent.resolved_at.is_(None),
    )):
        event.status, event.resolved_at = "resolved", now
    for key, event in events.items():
        if key not in seen:
            event.status, event.resolved_at = "resolved", now


def run_anomaly_scan(session: Session, claim: JobClaim, period: date, provider: LlmProvider) -> None:
    claim.renew(session)
    if session.get_bind().dialect.name == "postgresql":
        # Different periods may be started by different scheduler processes.
        session.execute(select(func.pg_advisory_xact_lock(728341, 1)))
    newest = session.scalar(select(func.max(AnomalyEvent.last_seen_on)))
    if newest is not None and newest > period:
        return
    scan(session, period, utc_now())
    session.commit()

    pending = session.scalars(select(AnomalyEvent.id).where(
        AnomalyEvent.last_seen_on == period,
        AnomalyEvent.resolved_at.is_(None),
        AnomalyEvent.ai_status.in_(("pending", "failed")),
        AnomalyEvent.ai_attempts < MAX_ATTEMPTS,
    ).order_by(AnomalyEvent.id)).all()
    session.commit()
    retry = False
    for event_id in pending:
        claim.renew(session)
        event = session.scalar(select(AnomalyEvent).where(
            AnomalyEvent.id == event_id, AnomalyEvent.last_seen_on == period,
            AnomalyEvent.resolved_at.is_(None), AnomalyEvent.ai_status != "completed",
            AnomalyEvent.ai_attempts < MAX_ATTEMPTS,
        ).with_for_update())
        if event is not None:
            event.ai_attempts += 1
            try:
                summary = explain(provider, "解釋異常並提供營運建議", {
                    "kind": event.kind, "rule": event.rule, "evidence": event.evidence,
                }, limit=500)
                event.ai_summary = redact(summary, getattr(provider, "api_key", ""))
                event.ai_status = "completed"
            except LlmError:
                event.ai_status = "failed"
                retry = True
        session.commit()
    if retry:
        raise RetryJob("部分異常的 AI 解釋生成失敗。")
