import pytest


def create_product(request_api, **changes):
    data = {"sku": "SKU-1", "name": "Coffee Filter", "price": "9.90", "stock": 5}
    return request_api("POST", "/products", json=data | changes)


def test_product_crud(request_api):
    response = create_product(request_api, sku=" SKU-1 ")
    assert response.status_code == 201
    product = response.json()
    assert product["sku"] == "SKU-1"
    assert product["price"] == "9.90"
    assert product["created_at"].endswith("Z")
    path = f"/products/{product['id']}"
    assert request_api("GET", path).json() == product

    updated = request_api("PATCH", path, json={"stock": 8, "price": "10.50"})
    assert updated.status_code == 200
    assert updated.json()["stock"] == 8
    assert updated.json()["price"] == "10.50"
    assert updated.json()["name"] == product["name"]
    assert updated.json()["updated_at"] > product["updated_at"]

    deleted = request_api("DELETE", path)
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert request_api("GET", path).status_code == 404


def test_duplicate_sku_and_invalid_patch(request_api):
    assert create_product(request_api).status_code == 201
    assert create_product(request_api).status_code == 409
    second = create_product(request_api, sku="SKU-2").json()
    path = f"/products/{second['id']}"

    assert request_api("PATCH", path, json={"sku": "SKU-1"}).status_code == 409
    assert request_api("PATCH", path, json={"stock": None}).status_code == 422
    assert request_api("PATCH", path, json={"id": 12}).status_code == 422
    assert request_api("GET", path).json()["sku"] == "SKU-2"


@pytest.mark.parametrize(
    "changes",
    [{"price": "-0.01"}, {"price": "1.234"}, {"stock": -1}, {"name": "   "}, {"sku": ""}],
)
def test_product_validation(request_api, changes):
    assert create_product(request_api, **changes).status_code == 422


def test_product_search_and_pagination(request_api):
    first = create_product(request_api, name="Filter 10%").json()
    second = create_product(request_api, sku="SKU-2", name="Filter 100", stock=9).json()
    create_product(request_api, sku="SKU-3", name="Filter 102", stock=10)
    create_product(request_api, sku="SKU-4", name="Scale", stock=5)

    page = request_api(
        "GET", "/products", params={"name": "fIlTeR", "stock_below": 10, "limit": 1, "offset": 1}
    ).json()
    assert page == {"items": [second | {"cover_image_id": None}], "total": 2, "limit": 1, "offset": 1}
    assert request_api("GET", "/products", params={"name": "%"}).json()["items"] == [first | {"cover_image_id": None}]
    assert request_api(
        "GET", "/products", params={"sku": "SKU-1", "min_stock": 5, "max_stock": 5}
    ).json()["items"] == [first | {"cover_image_id": None}]
    assert request_api("GET", "/products", params={"limit": 101}).status_code == 422
    assert request_api(
        "GET", "/products", params={"min_stock": 9, "max_stock": 5}
    ).status_code == 422


def test_sale_price_fulfillment_and_order_filters_compose(request_api):
    changes = {"name": "Filter", "fulfillment_type": "in_stock", "accepts_orders": False, "price": "10.10"}
    target = create_product(request_api, **changes).json()
    for index, changed in enumerate((
        {"name": "Scale"}, {"price": "10.09"}, {"price": "10.11"},
        {"fulfillment_type": "procurement"}, {"accepts_orders": True},
    ), 2):
        assert create_product(request_api, sku=f"SKU-{index}", **(changes | changed)).status_code == 201

    filters = {
        "name": "filt", "min_price": "10.10", "max_price": "10.10",
        "fulfillment_type": "in_stock", "accepts_orders": "false", "listing_status": "draft",
    }
    result = request_api("GET", "/products", params=filters).json()
    assert result["total"] == 1
    assert [item["id"] for item in result["items"]] == [target["id"]]
    assert request_api("GET", "/products", params=filters | {"min_price": "10.11"}).status_code == 422


def test_admin_can_manage_categories_fulfillment_and_orders(request_api):
    assert request_api("GET", "/product-categories").json() == []
    category = request_api("POST", "/product-categories", json={"name": " 餐廚用品 "})
    assert category.status_code == 201
    category_id = category.json()["id"]
    assert request_api("GET", "/product-categories").json() == [{"id": category_id, "name": "餐廚用品"}]
    assert request_api("POST", "/product-categories", json={"name": "餐廚用品"}).status_code == 409
    assert request_api("POST", "/product-categories", json={"name": " "}).status_code == 422
    assert request_api("POST", "/products", json={
        "sku": "NEW", "name": "New product", "price": "9.90",
    }).json()["stock"] == 0

    product = create_product(request_api).json()
    assert (product["category_id"], product["fulfillment_type"], product["accepts_orders"]) == (
        None, "procurement", False,
    )
    path = f"/products/{product['id']}"
    first = request_api("PATCH", path, json={
        "category_id": category_id, "fulfillment_type": "in_stock", "accepts_orders": True,
    })
    assert first.status_code == 200
    assert (first.json()["category_id"], first.json()["stock"], first.json()["accepts_orders"]) == (
        category_id, 5, True,
    )
    assert request_api("PATCH", path, json={"stock": 7, "price": "20.50"}).status_code == 200
    assert request_api("PATCH", path, json={
        "category_id": None, "fulfillment_type": "procurement", "accepts_orders": False,
    }).status_code == 200
    product = request_api("GET", path).json()
    assert (product["category_id"], product["stock"], product["price"], product["accepts_orders"]) == (
        None, 7, "20.50", False,
    )


def test_invalid_catalog_updates_leave_existing_product_intact(request_api):
    assert create_product(request_api, category_id=999).status_code == 404
    product = create_product(request_api).json()
    path = f"/products/{product['id']}"
    assert request_api("PATCH", path, json={"category_id": 999, "stock": 0}).status_code == 404
    assert request_api("PATCH", path, json={"category_id": 0}).status_code == 422
    assert request_api("PATCH", path, json={"fulfillment_type": "unknown"}).status_code == 422
    assert request_api("PATCH", path, json={"accepts_orders": "true"}).status_code == 422
    assert request_api("GET", path).json() == product
