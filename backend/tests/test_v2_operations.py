import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from fractions import Fraction
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from backend.app.api.agent import get_provider
from backend.app.config import Settings
from backend.app.db import build_engine
from backend.app.main import app
from backend.app.models import BackgroundJob, WeeklyReport
from backend.app.services import forecasting, jobs
from backend.app.services.anomalies import detect, run_anomaly_scan
from backend.app.services.jobs import claim_job, run_job
from backend.app.services.llm import AssistantReply, LlmError, TokenUsage
from backend.app.services.reporting import generate_weekly_report, previous_week_start
from backend.tests.test_analytics import create_order, create_product


@pytest.fixture
def job_engine(request_api):
    engine = build_engine(Settings().database_url)
    try:
        yield engine
    finally:
        engine.dispose()


class FakeSummary:
    name = "mock"
    model = "test-model"

    def __init__(self, response="建議核對庫存，並優先確認需求。"):
        self.calls = 0
        self.response = response

    def complete(self, messages, tools, *, timeout):
        self.calls += 1
        assert tools == []
        assert timeout > 0
        if self.response is None:
            raise LlmError("Unavailable")
        return AssistantReply(content=self.response)


def test_anomaly_rule_thresholds():
    assert [event.kind for event in detect(0, 15, 10)] == [
        "sales_spike", "low_stock", "stockout_risk",
    ]
    assert [event.kind for event in detect(10, 5, 10)] == ["sales_drop"]
    assert [event.kind for event in detect(10, 0, 5)] == ["sales_drop"]
    assert detect(20, 14, 10) == []
    assert detect(20, 4, 0) == []
    assert [event.kind for event in detect(10, 5, 0)] == ["sales_spike"]


def test_anomaly_schedule_dedup_review_and_resolution(request_api, job_engine):
    product = create_product(request_api, "LOW", 4)
    create_order(request_api, "2026-11-17T00:00:00+08:00", (product, 15))
    create_order(request_api, "2026-11-18T01:00:00+08:00", (product, 100), status="cancelled")
    provider = FakeSummary()

    def run(day):
        return run_job(job_engine, "anomalies", day, lambda session, claim: run_anomaly_scan(
            session, claim, day, provider,
        ))

    assert run(date(2026, 11, 19)) == "completed"
    assert run(date(2026, 11, 19)) == "skipped"
    assert run(date(2026, 11, 20)) == "completed"
    alert = request_api("GET", "/anomalies", params={"kind": "stockout_risk"}).json()["items"][0]
    assert alert["evidence"]["recent_units"] == 15
    assert alert["ai_status"] == "completed"
    assert alert["last_seen_on"] == "2026-11-20"
    assert provider.calls == 3
    assert request_api("GET", "/dashboard/summary").json()["unhandled_anomaly_count"] == 3

    path = f"/anomalies/{alert['id']}"
    assert request_api("PATCH", path, json={"status": "acknowledged"}).json()["status"] == "acknowledged"
    assert request_api("GET", "/dashboard/summary").json()["unhandled_anomaly_count"] == 2
    assert request_api("PATCH", f"/products/{product}", json={"stock": 20}).status_code == 200
    assert run(date(2026, 11, 21)) == "completed"
    assert request_api("GET", "/anomalies", params={"status": "resolved"}).json()["total"] == 2
    assert request_api("PATCH", path, json={"status": "open"}).status_code == 409


def test_concurrent_scheduler_claims_only_one_job(job_engine):
    def claim():
        with Session(job_engine) as session:
            return claim_job(session, "anomalies", date(2026, 11, 20))

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = [future.result() for future in (workers.submit(claim), workers.submit(claim))]
    assert sum(item is not None for item in (first, second)) == 1


def test_forecast_restock_backtesting_and_daily_boundaries(request_api, monkeypatch):
    today = date(2026, 11, 20)
    monkeypatch.setattr(forecasting, "taipei_today", lambda: today)
    product = create_product(request_api, "HISTORY", 7)
    create_order(request_api, "2026-09-25T00:00:00+08:00", (product, 1))
    create_order(request_api, "2026-11-19T23:59:59+08:00", (product, 14))
    create_order(request_api, "2026-11-20T00:00:00+08:00", (product, 80))
    response = request_api("POST", "/forecasts", json={
        "product_id": product, "horizon": 14, "lead_days": 8, "safety_stock": 5,
    })
    assert response.status_code == 201
    run = response.json()
    result = run["result"]
    assert result["history"][-1] == {"day": "2026-11-19", "units": 14}
    assert result["forecast"][0] == {"day": "2026-11-20", "units": 1.0}
    assert len(result["forecast"]) == 14
    assert result["restock"]["recommended_quantity"] == 6
    assert result["restock"]["stockout_on"] == "2026-11-26"
    assert {score["horizon"] for score in result["scores"]} == {7, 14, 30}
    assert request_api("GET", f"/forecasts/{run['id']}").json() == run
    items = request_api("GET", "/forecasts", params={"product_id": product}).json()["items"]
    assert len(items) == 1 and "result" not in items[0]
    assert request_api("POST", "/forecasts", json={"product_id": product, "horizon": 8}).status_code == 422

    short = forecasting.forecast([], today, 2, forecasting.ForecastRequest(product_id=product))
    assert short.forecast == [] and short.forecast_demand is None and short.restock is None
    restock = forecasting.calculate_restock(Fraction(0), today, 4, 7, 5)
    assert restock.cover_days is None and restock.stockout_on is None
    assert all(score.wape is None and score.mae == 0 for score in forecasting.evaluate([0] * 60))


def test_agent_trace_token_rounds_filters_redaction_and_large_results(request_api, monkeypatch):
    class MockAgent:
        name = "mock"
        model = "trace-model"
        api_key = "trace-secret-exact"

        def complete(self, messages, tools, *, timeout):
            assert self.api_key not in str(messages)
            assert "usage" not in str(messages[-1].get("usage", ""))
            usage = TokenUsage(prompt_tokens=10, completion_tokens=3, total_tokens=13)
            if messages[-1]["role"] == "tool":
                return AssistantReply(content=f"Bearer token-value {self.api_key} 完成", usage=usage)
            return AssistantReply.model_validate({
                "usage": usage.model_dump(), "tool_calls": [{
                    "id": "trace_1", "type": "function", "function": {
                        "name": "get_low_stock_products", "arguments": '{"threshold": 10}',
                    },
                }],
            })

    from backend.app.agent import orchestrator

    original = orchestrator.audit_result
    monkeypatch.setattr(orchestrator, "audit_result", lambda data, secret: original(
        {**data, "large": "字" * 12_000, "authorization": f"Bearer {secret}"}, secret,
    ))
    monkeypatch.setitem(app.dependency_overrides, get_provider, MockAgent)
    created = request_api("POST", "/agent/runs", json={"message": "請查看庫存 trace-secret-exact"})
    assert created.status_code == 201, created.text
    result = created.json()
    assert result["token_usage"]["totals"]["total_tokens"] == 26
    assert len(result["token_usage"]["rounds"]) == 2
    assert result["model"] == "trace-model"
    assert result["tool_executions"][0]["duration_ms"] >= 0
    assert result["tool_executions"][0]["result"]["truncated"]
    assert "token-value" not in created.text and "trace-secret-exact" not in created.text
    filters = {"provider": "mock", "status": "completed", "tool_name": "get_low_stock_products"}
    assert request_api("GET", "/agent/runs", params=filters).json()["total"] == 1
    assert request_api("GET", "/agent/runs", params=filters | {"provider": "groq"}).json()["total"] == 0
    assert request_api("GET", "/agent/runs", params=filters | {
        "end": "2020-01-01T00:00:00Z",
    }).json()["total"] == 0


def test_report_snapshot_retry_persistence_and_exports(request_api, job_engine, monkeypatch):
    period = date(2026, 11, 9)
    assert previous_week_start(date(2026, 11, 16)) == period
    assert previous_week_start(date(2026, 11, 22)) == period
    product = create_product(request_api, "=TEST", 3)
    create_order(request_api, "2026-11-08T23:59:59+08:00", (product, 2))
    create_order(request_api, "2026-11-09T00:00:00+08:00", (product, 8))
    create_order(request_api, "2026-11-10T00:00:00+08:00", (product, 99), status="pending")
    create_order(request_api, "2026-11-16T00:00:00+08:00", (product, 9))
    provider = FakeSummary("本週營收 99999 元。")

    def run():
        return run_job(job_engine, "reports", period, lambda session, claim: generate_weekly_report(
            session, claim, period, provider,
        ))

    assert run() == "retry"
    assert run() == "skipped"
    failed, = request_api("GET", "/reports", params={"status": "summary_failed"}).json()["items"]
    path = "/reports/" + failed["id"]
    report = request_api("GET", path).json()
    assert report["ai_summary"] is None
    assert report["metrics"]["current"] == {"revenue": "79.20", "units_sold": 8, "order_count": 1}
    assert report["metrics"]["comparison"]["units_pct"] == "300.00"
    assert len(report["metrics"]["daily"]) == 7

    pdf = request_api("GET", path + "/export", params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-1.7")
    assert "營運週報".encode("utf-16-be").hex().encode() in pdf.content
    workbook = request_api("GET", path + "/export", params={"format": "xlsx"})
    assert workbook.status_code == 200
    with ZipFile(io.BytesIO(workbook.content)) as archive:
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        namespace = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        for value in sheet.findall(".//s:c[@t='inlineStr']/s:is/s:t", namespace):
            if value.text == "=TEST":
                break
        else:
            pytest.fail("Formula-looking product name was not exported as text")
        assert sheet.find(".//s:f", namespace) is None
        assert sheet.find(".//s:c[@r='B3']/s:v", namespace).text == "79.20"

    create_order(request_api, "2026-11-11T00:00:00+08:00", (product, 10))
    with Session(job_engine) as session, session.begin():
        session.execute(update(BackgroundJob).values(next_attempt_at=jobs.utc_now() - timedelta(minutes=1)))
    provider.response = "銷量較前週上升，建議確認庫存能否跟上需求。"
    assert run() == "completed"
    assert run() == "skipped"
    final = request_api("GET", path).json()
    assert final["metrics"] == report["metrics"]
    assert final["ai_summary"] == provider.response
    assert provider.calls == 2
    with Session(job_engine) as session:
        assert session.scalar(select(func.count(WeeklyReport.id))) == 1
