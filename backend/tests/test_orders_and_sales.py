import pytest

START = "2026-11-01T00:00:00Z"
END = "2026-12-01T00:00:00Z"


def product(request_api, sku, price, *, name=None):
    response = request_api(
        "POST", "/products", json={"sku": sku, "name": name or sku, "price": price, "stock": 3}
    )
    assert response.status_code == 201
    return response.json()["id"]


def order(request_api, items, *, ordered_at=START, status="completed"):
    return request_api(
        "POST", "/orders", json={"ordered_at": ordered_at, "status": status, "items": items}
    )


def test_create_and_read_order_preserves_stock_and_price(request_api):
    product_id = product(request_api, "A", "10.20")
    other_id = product(request_api, "B", "4.00")
    response = order(
        request_api,
        [{"product_id": product_id, "quantity": 8}, {"product_id": other_id, "quantity": 1}],
        ordered_at="2026-11-01T08:00:00+08:00",
    )
    assert response.status_code == 201
    created = response.json()
    assert created["status"] == "completed"
    assert created["ordered_at"] == START
    assert [item["unit_price"] for item in created["items"]] == ["10.20", "4.00"]
    assert [item["product"] for item in created["items"]] == [
        {"name": "A", "sku": "A"}, {"name": "B", "sku": "B"},
    ]

    product_path = f"/products/{product_id}"
    assert request_api("GET", product_path).json()["stock"] == 3
    assert request_api("PATCH", product_path, json={"price": "99.00"}).status_code == 200
    assert request_api("GET", f"/orders/{created['id']}").json() == created
    assert request_api("DELETE", product_path).status_code == 409
    assert request_api("GET", product_path).status_code == 200
    assert request_api("GET", "/orders/999").status_code == 404


def test_bad_order_does_not_create_an_order(request_api):
    product_id = product(request_api, "A", "2.00")
    valid_item = {"product_id": product_id, "quantity": 1}
    assert order(
        request_api, [valid_item, {"product_id": 999, "quantity": 2}]
    ).status_code == 404
    assert order(request_api, [valid_item, valid_item]).status_code == 422
    assert order(request_api, [valid_item | {"quantity": 0}]).status_code == 422
    assert order(request_api, [], status="invalid").status_code == 422
    assert order(request_api, [valid_item], ordered_at="2026-11-01T00:00:00").status_code == 422
    assert request_api("GET", "/orders").json()["total"] == 0
    assert request_api("DELETE", f"/products/{product_id}").status_code == 204


def test_order_pagination_and_sales_summary(request_api):
    first = product(request_api, "A", "9.90")
    second = product(request_api, "B", "2.25")
    first_item = {"product_id": first, "quantity": 3}
    second_item = {"product_id": second, "quantity": 2}

    for timestamp, status, items in [
        (START, "completed", [first_item, second_item]),
        (START, "completed", [first_item]),
        (START, "pending", [first_item]),
        (START, "cancelled", [first_item]),
        ("2026-10-31T23:59:59Z", "completed", [first_item]),
        (END, "completed", [first_item]),
    ]:
        assert order(request_api, items, ordered_at=timestamp, status=status).status_code == 201

    params = {"start": "2026-11-01T08:00:00+08:00", "end": END}
    page = request_api(
        "GET", "/orders", params=params | {"status": "completed", "limit": 1, "offset": 1}
    ).json()
    assert page["total"] == 2
    assert page["items"][0]["id"] == 1

    summary = request_api("GET", "/sales/summary", params=params).json()
    assert summary == {
        "start": START, "end": END, "units_sold": 8, "revenue": "63.90",
        "items": [
            {"product_id": first, "sku": "A", "name": "A", "units_sold": 6, "revenue": "59.40"},
            {"product_id": second, "sku": "B", "name": "B", "units_sold": 2, "revenue": "4.50"},
        ],
    }
    filtered = request_api("GET", "/sales/summary", params=params | {"product_id": second}).json()
    assert filtered["units_sold"] == 2
    assert filtered["revenue"] == "4.50"
    assert filtered["items"] == [summary["items"][1]]

    empty = request_api("GET", "/sales/summary", params=params | {"product_id": 999}).json()
    assert empty["units_sold"] == 0
    assert empty["revenue"] == "0.00"
    assert empty["items"] == []


def test_order_product_search_preserves_all_items_and_counts_unique_orders(request_api):
    cable = product(request_api, "CAB-001", "2.50", name="USB 線 100%")
    spare = product(request_api, "CAB-002", "3.25", name="USB 備用線")
    pad = product(request_api, "PAD-001", "7.00", name="桌墊 100x")
    items = [{"product_id": product_id, "quantity": 2} for product_id in (cable, spare, pad)]
    completed = order(request_api, items).json()
    pending = order(request_api, items[:1], status="pending").json()
    order(request_api, items[-1:])

    matched = request_api("GET", "/orders", params={
        "product": " usb ", "status": "completed", "start": START, "end": END, "limit": 1,
    }).json()
    assert matched["total"] == 1
    assert matched["items"][0]["id"] == completed["id"]
    assert [(item["product"]["name"], item["quantity"]) for item in matched["items"][0]["items"]] == [
        ("USB 線 100%", 2), ("USB 備用線", 2), ("桌墊 100x", 2),
    ]

    by_sku = request_api("GET", "/orders", params={"product": "CAB-001"}).json()
    assert by_sku["total"] == 2
    assert [item["id"] for item in by_sku["items"]] == [pending["id"], completed["id"]]
    assert request_api("GET", "/orders", params={"product": "CAB-00"}).json()["total"] == 0
    assert request_api("GET", "/orders", params={"product": "100%"}).json()["total"] == 2
    assert request_api("GET", "/orders", params={"product": "x" * 201}).status_code == 422


def test_order_revenue_sums_complete_matching_orders_across_pages(request_api):
    selected = product(request_api, "SELECTED", "10.20", name="同名商品")
    other = product(request_api, "OTHER", "4.00", name="同名商品")
    selected_item = {"product_id": selected, "quantity": 2}
    other_item = {"product_id": other, "quantity": 3}

    for items, status, ordered_at in [
        ([selected_item, other_item], "completed", START),
        ([selected_item | {"quantity": 1}], "completed", START),
        ([selected_item], "pending", START),
        ([selected_item], "cancelled", START),
        ([other_item], "completed", START),
        ([selected_item], "completed", "2026-10-31T23:59:59Z"),
        ([selected_item], "completed", END),
    ]:
        assert order(request_api, items, status=status, ordered_at=ordered_at).status_code == 201
    assert request_api("PATCH", f"/products/{selected}", json={"price": "99.00"}).status_code == 200

    filters = {"product_id": selected, "start": START, "end": END, "limit": 1}
    for offset in (0, 1, 4):
        page = request_api("GET", "/orders", params=filters | {"offset": offset}).json()
        assert page["total"] == 4
        assert page["revenue"] == "42.60"
        assert len(page["items"]) == (1 if offset < 4 else 0)

    completed = request_api("GET", "/orders", params=filters | {"status": "completed"}).json()
    assert (completed["total"], completed["revenue"]) == (2, "42.60")
    for status in ("pending", "cancelled"):
        unpaid = request_api("GET", "/orders", params=filters | {"status": status}).json()
        assert (unpaid["total"], unpaid["revenue"]) == (1, "0.00")
    empty = request_api("GET", "/orders", params=filters | {"product_id": 999}).json()
    assert (empty["total"], empty["revenue"], empty["items"]) == (0, "0.00", [])
    assert request_api("GET", "/orders", params={"product_id": 0}).status_code == 422


@pytest.mark.parametrize("endpoint", ["/orders", "/sales/summary"])
def test_rejects_invalid_date_range(request_api, endpoint):
    assert request_api("GET", endpoint, params={"start": END, "end": START}).status_code == 422
    assert request_api(
        "GET", endpoint, params={"start": "2026-11-01T00:00:00", "end": END}
    ).status_code == 422
