from datetime import datetime

import pytest

from backend.app.services import analytics


def create_product(request_api, sku, stock, price="9.90"):
    created = request_api(
        "POST", "/products", json={"name": sku, "sku": sku, "stock": stock, "price": price},
    )
    assert created.status_code == 201
    return created.json()["id"]


def create_order(request_api, ordered_at, *items, status="completed"):
    created = request_api(
        "POST", "/orders", json={
            "ordered_at": ordered_at, "status": status,
            "items": [{"product_id": product_id, "quantity": count} for product_id, count in items],
        },
    )
    assert created.status_code == 201


def test_daily_sales_apply_taipei_midnight_and_fill_empty_buckets(request_api):
    first = create_product(request_api, "FIRST", 8)
    second = create_product(request_api, "SECOND", 12, "2.10")
    create_order(request_api, "2026-11-17T15:59:59Z", (first, 10))
    create_order(request_api, "2026-11-17T16:00:00Z", (first, 2), (second, 1))
    create_order(request_api, "2026-11-17T17:00:00Z", (first, 99), status="cancelled")
    create_order(request_api, "2026-11-18T16:00:00Z", (first, 99), status="pending")
    create_order(request_api, "2026-11-19T16:00:00Z", (second, 3))
    create_order(request_api, "2026-11-20T16:00:00Z", (first, 10))
    assert request_api("PATCH", f"/products/{first}", json={"price": "50.00"}).status_code == 200

    filters = {"start": "2026-11-18T00:00:00+08:00", "end": "2026-11-21T00:00:00+08:00"}
    response = request_api("GET", "/analytics/sales", params=filters)
    assert response.status_code == 200
    result = response.json()
    assert result["timezone"] == "Asia/Taipei"
    assert result["granularity"] == "day"
    assert result["units_sold"] == 6
    assert result["revenue"] == "28.20"
    assert [bucket["bucket_start"] for bucket in result["buckets"]] == [
        "2026-11-17T16:00:00Z", "2026-11-18T16:00:00Z", "2026-11-19T16:00:00Z",
    ]
    assert [bucket["units_sold"] for bucket in result["buckets"]] == [3, 0, 3]
    assert [bucket["revenue"] for bucket in result["buckets"]] == ["21.90", "0.00", "6.30"]

    response = request_api("GET", "/analytics/sales", params=filters | {"product_id": first})
    assert response.status_code == 200
    assert response.json()["revenue"] == "19.80"
    assert [bucket["units_sold"] for bucket in response.json()["buckets"]] == [2, 0, 0]


def test_sales_granularities_and_partial_buckets_match_totals(request_api):
    product = create_product(request_api, "BOUNDARY", 5)
    create_order(request_api, "2026-12-31T15:00:00Z", (product, 12))
    create_order(request_api, "2026-12-31T15:59:59Z", (product, 2))
    create_order(request_api, "2026-12-31T16:00:00Z", (product, 3))
    create_order(request_api, "2026-12-31T17:00:00Z", (product, 12))
    filters = {"start": "2026-12-31T15:30:00Z", "end": "2026-12-31T17:00:00Z"}

    for granularity, first_start in (
        ("hour", "2026-12-31T15:00:00Z"),
        ("day", "2026-12-30T16:00:00Z"),
        ("month", "2026-11-30T16:00:00Z"),
        ("year", "2025-12-31T16:00:00Z"),
    ):
        response = request_api("GET", "/analytics/sales", params=filters | {"granularity": granularity})
        assert response.status_code == 200
        data = response.json()
        assert data["units_sold"] == 5
        assert data["revenue"] == "49.50"
        assert [bucket["units_sold"] for bucket in data["buckets"]] == [2, 3]
        assert data["buckets"][0]["bucket_start"] == first_start
        assert data["buckets"][1]["bucket_start"] == "2026-12-31T16:00:00Z"


def test_dashboard_summary_inventory_and_rankings(request_api, monkeypatch):
    monkeypatch.setattr(analytics, "utc_now", lambda: datetime(2026, 11, 18, 4))
    zero = create_product(request_api, "ZERO", 0)
    low = create_product(request_api, "LOW", 4)
    medium = create_product(request_api, "MEDIUM", 10)
    high = create_product(request_api, "HIGH", 20)
    create_order(request_api, "2026-11-17T15:59:59Z", (medium, 3))
    create_order(request_api, "2026-11-17T16:00:00Z", (low, 2), (medium, 1))
    create_order(request_api, "2026-11-18T01:00:00Z", (low, 3))
    create_order(request_api, "2026-11-18T02:00:00Z", (high, 10), status="cancelled")
    create_order(request_api, "2026-11-18T10:00:00Z", (high, 10))

    summary = request_api("GET", "/dashboard/summary").json()
    assert summary == {
        "as_of": "2026-11-18T04:00:00Z",
        "timezone": "Asia/Taipei",
        "today_revenue": "59.40",
        "today_units_sold": 6,
        "today_orders": 2,
        "total_stock": 34,
        "sku_count": 4,
        "low_stock_count": 2,
        "low_stock_below": 10,
        "unhandled_anomaly_count": 0,
    }

    inventory = request_api("GET", "/analytics/inventory").json()
    assert [band["sku_count"] for band in inventory["distribution"]] == [1, 1, 1, 1]
    assert [row["product_id"] for row in inventory["low_stock"]] == [zero, low]

    filters = {"start": "2026-11-17T16:00:00Z", "end": "2026-11-18T04:00:00Z", "limit": 2}
    rankings = request_api("GET", "/analytics/sales/rankings", params=filters).json()
    assert [row["product_id"] for row in rankings["best_sellers"]] == [low, medium]
    assert [row["product_id"] for row in rankings["slow_sellers"]] == [zero, high]
    assert rankings["best_sellers"][0]["revenue"] == "49.50"


def test_daily_series_supports_a_full_leap_year(request_api):
    response = request_api("GET", "/analytics/sales", params={
        "start": "2028-01-01T00:00:00+08:00", "end": "2029-01-01T00:00:00+08:00",
    })
    assert response.status_code == 200
    assert len(response.json()["buckets"]) == 366
    assert response.json()["revenue"] == "0.00"


@pytest.mark.parametrize("params", [
    {"start": "2026-11-18T00:00:00", "end": "2026-11-19T00:00:00Z"},
    {"start": "2026-11-19T00:00:00Z", "end": "2026-11-18T00:00:00Z"},
    {"start": "2026-11-01T00:00:00Z", "end": "2026-12-01T00:00:00Z", "granularity": "hour"},
])
def test_analytics_rejects_invalid_ranges(request_api, params):
    assert request_api("GET", "/analytics/sales", params=params).status_code == 422
