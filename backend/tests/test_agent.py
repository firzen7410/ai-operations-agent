import json
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest

from backend.app.agent.orchestrator import MAX_TOOL_CALLS
from backend.app.api.agent import get_provider
from backend.app.main import app
from backend.app.services import forecasting
from backend.app.services.analytics import taipei_midnight, taipei_today
from backend.app.services.llm import GroqProvider

START = "2026-10-19T00:00:00Z"
END = "2026-11-18T00:00:00Z"


@pytest.fixture
def groq_mock(monkeypatch):
    handler = Mock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        monkeypatch.setitem(
            app.dependency_overrides, get_provider, lambda: GroqProvider(client, "test-key")
        )
        yield handler


def reply(*, text=None, calls=None, usage=None, finish_reason=None):
    return httpx.Response(200, json={
        "choices": [{
            "message": {"role": "assistant", "content": text, "tool_calls": calls},
            "finish_reason": finish_reason,
        }],
        "usage": usage,
    })


def tool_call(name, arguments, *, call_id="call_1"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


def create_product(request_api, sku, stock):
    created = request_api("POST", "/products", json={
        "sku": sku, "name": f"Product {sku}", "price": "9.90", "stock": stock,
    })
    assert created.status_code == 201
    return created.json()["id"]


def create_order(request_api, product_id, quantity, status="completed", ordered_at=START):
    created = request_api("POST", "/orders", json={
        "ordered_at": ordered_at, "status": status,
        "items": [{"product_id": product_id, "quantity": quantity}],
    })
    assert created.status_code == 201


def test_agent_runs_tools_and_persists_restock_result(request_api, groq_mock):
    eligible = create_product(request_api, "eligible", 4)
    stock_boundary = create_product(request_api, "stock-boundary", 10)
    sales_boundary = create_product(request_api, "sales-boundary", 3)
    create_order(request_api, eligible, 31)
    create_order(request_api, eligible, 100, status="cancelled")
    create_order(request_api, eligible, 100, ordered_at=END)
    create_order(request_api, stock_boundary, 50)
    create_order(request_api, sales_boundary, 20)

    calls = [
        tool_call("get_low_stock_products", {"threshold": 10}, call_id="stock"),
        tool_call("get_sales_summary", {
            "start": START, "end": END, "product_id": eligible,
        }, call_id="sales"),
        tool_call("calculate_restock", {
            "start": START, "end": END, "stock_below": 10, "units_sold_above": 20,
        }, call_id="restock"),
    ]
    groq_mock.side_effect = [*(reply(calls=[call]) for call in calls), reply(text="建議補貨 16 件。")]
    result = request_api("POST", "/agent/runs", json={"message": " 補貨建議 "})
    assert result.status_code == 201
    run = result.json()
    assert run["status"] == "completed"
    assert run["user_message"] == "補貨建議"
    assert run["response"] == "建議補貨 16 件。"
    assert run["completed_at"].endswith("Z")
    stock, sales, restock = run["tool_executions"]
    assert all(step["status"] == "success" for step in (stock, sales, restock))
    assert stock["result"]["total"] == 2
    assert sales["result"]["units_sold"] == 31
    assert sales["result"]["revenue"] == "306.90"
    assert restock["result"]["total"] == 1
    assert restock["result"]["items"] == [{
        "product_id": eligible, "sku": "eligible", "name": "Product eligible",
        "stock": 4, "units_sold": 31, "average_daily_units": "1.03",
        "lead_time_units": 15, "recommended_quantity": 16,
    }]

    outgoing = [json.loads(call.args[0].content) for call in groq_mock.call_args_list]
    assert [tool["function"]["name"] for tool in outgoing[0]["tools"]] == [
        "get_low_stock_products", "get_sales_summary", "get_sales_trend", "get_sales_growth",
        "calculate_restock", "prioritize_restock",
    ]
    history = outgoing[-1]["messages"]
    assert [item["tool_call_id"] for item in history if item["role"] == "tool"] == [
        "stock", "sales", "restock",
    ]
    assert json.loads(history[-1]["content"])["data"] == restock["result"]
    assert request_api("GET", f"/agent/runs/{run['id']}").json() == run


def test_agent_prioritizes_restock_and_reports_registered_tools_and_usage(request_api, groq_mock, monkeypatch):
    today = taipei_today()
    as_of = today - timedelta(days=1)
    monkeypatch.setattr(forecasting, "taipei_today", lambda: as_of)
    history_start = as_of - timedelta(days=14)
    history_time = taipei_midnight(history_start).isoformat()
    early = taipei_midnight(history_start - timedelta(days=1)).isoformat()
    create_product(request_api, "NEEDS-HISTORY", 0)
    for sku, stock, quantity in (("AT-RISK", 0, 14), ("LOWER-GAP", 5, 28),
                                 ("HIGHER-GAP", 7, 42), ("BUFFER", 14, 14)):
        item = create_product(request_api, sku, stock)
        create_order(request_api, item, quantity, ordered_at=history_time)
        create_order(request_api, item, 100, status="cancelled", ordered_at=history_time)
        create_order(request_api, item, 100, status="pending", ordered_at=history_time)
        create_order(request_api, item, 100, ordered_at=taipei_midnight(as_of).isoformat())
    no_sales = create_product(request_api, "NO-RECENT-SALES", 0)
    create_order(request_api, no_sales, 100, ordered_at=early)

    catalog = request_api("GET", "/agent/tools").json()
    assert catalog[-1]["name"] == "prioritize_restock"
    assert catalog[-1]["label"] == "補貨優先排序"
    assert catalog[-1]["description"]
    groq_mock.assert_not_called()
    groq_mock.side_effect = [
        reply(calls=[tool_call("prioritize_restock", {"lead_days": 10, "safety_stock": 5, "limit": 3})],
              usage={"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}),
        reply(text="建議依缺貨風險安排補貨。",
              usage={"prompt_tokens": 150, "completion_tokens": 25, "total_tokens": 175}),
    ]
    run = request_api("POST", "/agent/runs", json={
        "message": "交期 10 天，安全庫存 5 件，列出最急著補貨的 3 個商品。",
    }).json()
    assert run["status"] == "completed"
    execution, = run["tool_executions"]
    assert execution["status"] == "success", execution
    result = execution["result"]
    assert result["history_start"] == history_start.isoformat()
    assert result["as_of"] == as_of.isoformat()
    assert result["arrival_on"] == (as_of + timedelta(days=10)).isoformat()
    assert result["evaluated_count"] == 6
    assert result["total"] == 4
    assert [item["sku"] for item in result["items"]] == ["AT-RISK", "HIGHER-GAP", "LOWER-GAP"]
    assert [item["recent_units"] for item in result["items"]] == [14, 42, 28]
    assert [item["lead_shortfall"] for item in result["items"]] == [10, 23, 15]
    assert [item["recommended_quantity"] for item in result["items"]] == [15, 28, 20]
    assert [item["stockout_on"] for item in result["items"]] == [
        as_of.isoformat(), (as_of + timedelta(days=2)).isoformat(), (as_of + timedelta(days=2)).isoformat(),
    ]
    assert all(item["stockout_before_arrival"] for item in result["items"])
    assert result["insufficient_history_count"] == result["no_recent_sales_count"] == 1
    assert result["insufficient_history"][0]["sku"] == "NEEDS-HISTORY"
    assert run["token_usage"]["totals"] == {"prompt_tokens": 250, "completion_tokens": 35, "total_tokens": 285}
    assert run["token_usage"]["complete"] is True
    history = request_api("GET", "/agent/runs", params={"tool_name": "prioritize_restock"}).json()
    assert history["items"][0]["token_usage"] == run["token_usage"]
    outgoing = json.loads(groq_mock.call_args_list[0].args[0].content)
    assert [item["name"] for item in catalog] == [tool["function"]["name"] for tool in outgoing["tools"]]
    assert "For replenishment priority" in outgoing["messages"][0]["content"]
    assert request_api("GET", "/forecasts").json()["total"] == 0


def test_agent_rejects_invalid_restock_priorities_and_marks_partial_token_counts(request_api, groq_mock):
    groq_mock.side_effect = [
        reply(calls=[tool_call("prioritize_restock", {"lead_days": 0, "limit": 100})]),
        reply(text="", finish_reason="length",
              usage={"prompt_tokens": 31, "completion_tokens": 4, "total_tokens": 35}),
    ]
    run = request_api("POST", "/agent/runs", json={"message": "補貨優先排序"}).json()
    assert run["status"] == "failed"
    assert run["token_usage"]["complete"] is False
    assert run["token_usage"]["totals"]["total_tokens"] == 35
    assert [entry["round"] for entry in run["token_usage"]["rounds"]] == [2]
    execution, = run["tool_executions"]
    assert execution["status"] == "failed"
    assert execution["arguments"] is None


def test_agent_product_trends_and_growth_use_completed_sales(request_api, groq_mock):
    fast = create_product(request_api, "FAST", 10)
    slow = create_product(request_api, "SLOW", 10)
    new = create_product(request_api, "NEW", 10)
    previous, start, end = (
        "2026-11-15T00:00:00+08:00", "2026-11-17T00:00:00+08:00", "2026-11-19T00:00:00+08:00",
    )
    create_order(request_api, fast, 2, ordered_at=previous)
    create_order(request_api, slow, 20, ordered_at=previous)
    create_order(request_api, fast, 6, ordered_at=start)
    create_order(request_api, slow, 30, ordered_at=start)
    create_order(request_api, new, 10, ordered_at=start)
    create_order(request_api, slow, 100, status="cancelled", ordered_at=start)
    filters = {"start": start, "end": end}
    groq_mock.side_effect = [
        reply(calls=[tool_call("get_sales_trend", filters | {"sku": "FAST"}, call_id="trend")]),
        reply(calls=[tool_call("get_sales_growth", filters, call_id="growth")]),
        reply(text="已整理銷量趨勢及成長排行。"),
    ]
    run = request_api("POST", "/agent/runs", json={"message": "查 FAST 的趨勢和成長排行"}).json()
    assert run["status"] == "completed"
    trend, growth = [step["result"] for step in run["tool_executions"]]
    assert trend["product"]["product_id"] == fast
    assert [bucket["units_sold"] for bucket in trend["buckets"]] == [6, 0]
    assert [item["sku"] for item in growth["items"]] == ["FAST", "SLOW"]
    assert [item["growth_pct"] for item in growth["items"]] == ["200.00", "50.00"]
    assert growth["zero_baselines_excluded"]


def test_agent_rejects_unknown_and_invalid_tools_without_saving_raw_args(request_api, groq_mock):
    groq_mock.side_effect = [
        reply(calls=[tool_call("execute_sql", {"command": "private text"})]),
        reply(calls=[tool_call("get_low_stock_products", {
            "threshold": "wrong", "other": "private text",
        }, call_id="call_2")]),
        reply(text="無法查詢。"),
    ]

    result = request_api("POST", "/agent/runs", json={"message": "請查詢庫存"})
    steps = result.json()["tool_executions"]
    assert [step["status"] for step in steps] == ["failed", "failed"]
    assert all(step["arguments"] is None and step["result"] is None for step in steps)
    assert "不在允許清單" in steps[0]["error_message"]
    assert "threshold" in steps[1]["error_message"]
    assert "private text" not in result.text


def test_stock_changes_use_product_api(request_api, groq_mock):
    product_id = create_product(request_api, "RETIRED", 8)
    call = tool_call("propose_stock_change", {"sku": "RETIRED", "target_stock": 30})
    groq_mock.side_effect = [reply(calls=[call]), reply(text="請在商品管理頁編輯庫存。")]

    response = request_api(
        "POST", "/agent/runs", json={"message": "把 SKU RETIRED 的庫存設為 30 件"}
    )
    assert response.status_code == 201
    run = response.json()
    execution, = run["tool_executions"]
    assert execution["status"] == "failed"
    assert "不在允許清單" in execution["error_message"]
    assert execution["result"] is None
    assert "stock_adjustment_proposals" not in run

    product_path = f"/products/{product_id}"
    assert request_api("GET", product_path).json()["stock"] == 8
    retired = f"/agent/runs/{run['id']}/stock-adjustment-proposals/{uuid4()}/decision"
    assert request_api("POST", retired, json={"decision": "approve"}).status_code == 404

    updated = request_api("PATCH", product_path, json={"stock": 30})
    assert updated.status_code == 200
    assert request_api("GET", product_path).json()["stock"] == 30


def test_agent_enforces_tool_limit_and_persists_failure(request_api, groq_mock):
    groq_mock.side_effect = [
        reply(calls=[tool_call("get_low_stock_products", {"threshold": 10}, call_id=f"call_{i}")])
        for i in range(MAX_TOOL_CALLS + 1)
    ]

    run = request_api("POST", "/agent/runs", json={"message": "請查詢庫存"}).json()
    assert run["status"] == "failed"
    assert "上限" in run["error_message"]
    assert len(run["tool_executions"]) == MAX_TOOL_CALLS
    assert groq_mock.call_count == MAX_TOOL_CALLS + 1
    assert "tools" not in json.loads(groq_mock.call_args.args[0].content)
    assert request_api("GET", f"/agent/runs/{run['id']}").json() == run


def test_provider_error_leaves_auditable_run(request_api, groq_mock):
    groq_mock.side_effect = httpx.ReadTimeout("private transport details")

    result = request_api("POST", "/agent/runs", json={"message": "測試"})
    assert result.status_code == 201
    run = result.json()
    assert run["status"] == "failed"
    assert run["completed_at"]
    assert run["tool_executions"] == []
    assert "逾時" in run["error_message"]
    assert "private transport details" not in result.text


def test_agent_validates_message_and_run_id(request_api, groq_mock):
    assert request_api("POST", "/agent/runs", json={"message": "  "}).status_code == 422
    assert request_api("POST", "/agent/runs", json={"message": "a" * 2001}).status_code == 422
    assert request_api("GET", "/agent/runs/not-a-uuid").status_code == 422
    assert request_api("GET", f"/agent/runs/{uuid4()}").status_code == 404
    groq_mock.assert_not_called()
