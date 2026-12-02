import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.models import Account, CustomerProfile, Order, OrderItem, Product
from backend.app.services import account_access as access, checkout

ENDPOINT = "/shop/orders"


def item(product_id=1, quantity=2, expected_unit_price="12.95"):
    return {"product_id": product_id, "quantity": quantity, "expected_unit_price": expected_unit_price}


@pytest.fixture
def checkout_accounts(api_database):
    with Session(api_database, expire_on_commit=False) as session, session.begin():
        first, second = Account(), Account()
        session.add_all([first, second])
        session.flush()
        for account in (first, second):
            session.add(CustomerProfile(
                account_id=account.id, email=f"buyer-{account.id}@example.test", password_hash="",
                name=f"測試客戶 {account.id}", national_id="A100000000", birth_date=date(1990, 1, 1),
            ))
        credentials = [(account.id, access.create_session(session, account)) for account in (first, second)]
        for product_id, accepts_orders, publication_status, fulfillment_type, price_cents in (
            (1, True, "published", "procurement", 1295),
            (2, True, "published", "procurement", 700),
            (3, False, "published", "procurement", 1295),
            (4, True, "draft", "procurement", 1295),
            (5, True, "published", "in_stock", 1295),
        ):
            session.add(Product(
                id=product_id, sku=f"SHOP-{product_id}", name=f"Product {product_id}", stock=2,
                price_cents=price_cents, accepts_orders=accepts_orders, publication_status=publication_status,
                fulfillment_type=fulfillment_type,
            ))
    return credentials


def authentication(token, key):
    return {
        "cookies": {access.SESSION_COOKIE: token},
        "headers": {access.CSRF_HEADER: access.csrf_token(token), "Idempotency-Key": str(key)},
    }


def submit(send, token, key, items):
    return send("POST", ENDPOINT, json={"items": items}, **authentication(token, key))


def test_checkout_snapshot_and_replay_scoped_to_the_customer(
    api_database, checkout_accounts, anonymous_api, request_api,
):
    (customer_id, token), (other_id, other_token) = checkout_accounts
    key = uuid4()
    cart = [item(), item(2, 1, "7.00")]
    before = datetime.now(UTC)
    created = submit(anonymous_api, token, key, cart)
    assert created.status_code == 201, created.text
    assert created.headers["cache-control"] == "no-store"
    order = created.json()
    assert before <= datetime.fromisoformat(order["ordered_at"]) <= datetime.now(UTC)
    assert order["status"] == "pending"
    assert order["total"] == "32.90"
    assert order["items"] == [
        {"product_id": 1, "quantity": 2, "unit_price": "12.95"},
        {"product_id": 2, "quantity": 1, "unit_price": "7.00"},
    ]

    assert request_api("PATCH", "/products/1", json={"price": "13.50", "accepts_orders": False}).status_code == 200
    repeated = submit(anonymous_api, token, key, list(reversed(cart)))
    assert repeated.status_code == 200
    assert repeated.json() == order
    assert submit(anonymous_api, token, key, [item(quantity=1)]).status_code == 409
    other = submit(anonymous_api, other_token, key, [item(2, 1, "7.00")])
    assert other.status_code == 201
    assert other.json()["id"] != order["id"]

    with Session(api_database) as session:
        assert session.get(Order, order["id"]).customer_id == customer_id
        assert session.get(Order, other.json()["id"]).customer_id == other_id
        assert session.get(Product, 1).stock == 2
    assert request_api("GET", f"/orders/{order['id']}").json()["items"][0]["unit_price"] == "12.95"
    orders = request_api("GET", "/orders", params={
        "start": before.isoformat(), "end": (before + timedelta(days=1)).isoformat(),
    }).json()
    assert orders["total"] == 2
    assert orders["revenue"] == "0.00"


def test_checkout_auth_validation_availability_and_price_confirmation(
    api_database, checkout_accounts, anonymous_api, request_api,
):
    _, token = checkout_accounts[0]
    key = uuid4()
    auth = authentication(token, key)
    assert anonymous_api("POST", ENDPOINT, json={"items": [item()]}).status_code == 401
    assert request_api("POST", ENDPOINT, json={"items": [item()]}).status_code == 403
    assert anonymous_api(
        "POST", ENDPOINT, json={"items": [item()]}, cookies=auth["cookies"], headers={"Idempotency-Key": str(key)},
    ).status_code == 403
    assert anonymous_api("POST", ENDPOINT, json={
        "customer_id": 999, "status": "completed", "items": [item()],
    }, **auth).status_code == 422
    assert anonymous_api(
        "POST", ENDPOINT, json={"items": [item()]}, cookies=auth["cookies"],
        headers={**auth["headers"], "Idempotency-Key": "invalid"},
    ).status_code == 422
    for invalid in ([], [item(quantity=0)], [item(quantity=10_001)], [item(), item()]):
        assert submit(anonymous_api, token, key, invalid).status_code == 422

    assert submit(anonymous_api, token, key, [item(), item(3)]).status_code == 409
    assert submit(anonymous_api, token, key, [item(), item(4)]).status_code == 404
    assert submit(anonymous_api, token, key, [item(), item(5)]).status_code == 409
    stale = submit(anonymous_api, token, key, [item(expected_unit_price="10.00"), item(2)])
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "price_changed"
    assert stale.json()["detail"]["items"] == [
        {"product_id": 1, "current_unit_price": "12.95"},
        {"product_id": 2, "current_unit_price": "7.00"},
    ]
    with Session(api_database) as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 0
        assert session.scalar(select(func.count()).select_from(OrderItem)) == 0
    assert submit(anonymous_api, token, key, [item(), item(2, 2, "7.00")]).status_code == 201


def test_concurrent_checkout_retries_only_create_one_order(api_database, checkout_accounts):
    _, token = checkout_accounts[0]
    auth = authentication(token, uuid4())

    async def concurrent_requests():
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="https://localhost", **auth,
            ) as client:
                return await asyncio.gather(*(
                    client.post(ENDPOINT, json={"items": [item()]}) for _ in range(2)
                ))

    responses = asyncio.run(concurrent_requests())
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert responses[0].json() == responses[1].json()
    with Session(api_database) as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 1
        assert session.scalar(select(func.count()).select_from(OrderItem)) == 1


def test_failed_checkout_commit_rolls_back_order_and_items(
    api_database, checkout_accounts, anonymous_api, monkeypatch,
):
    _, token = checkout_accounts[0]
    key = uuid4()

    def fail_commit(session):
        session.flush()
        raise RuntimeError("Simulated database failure")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="Simulated database failure"):
            submit(anonymous_api, token, key, [item()])

    with Session(api_database) as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 0
        assert session.scalar(select(func.count()).select_from(OrderItem)) == 0
    assert submit(anonymous_api, token, key, [item()]).status_code == 201


def test_customer_orders_and_admin_customer_visibility(checkout_accounts, anonymous_api, request_api):
    (first_id, first_token), (second_id, second_token) = checkout_accounts
    first = submit(anonymous_api, first_token, uuid4(), [item()]).json()
    another = submit(anonymous_api, first_token, uuid4(), [item(2, 1, "7.00")]).json()
    second = submit(anonymous_api, second_token, uuid4(), [item(quantity=1)]).json()
    legacy = request_api("POST", "/orders", json={
        "status": "pending", "ordered_at": "2026-11-01T00:00:00Z",
        "items": [{"product_id": 1, "quantity": 1}],
    }).json()

    def customer_get(token, path, **kwargs):
        return anonymous_api("GET", path, cookies={access.SESSION_COOKIE: token}, **kwargs)

    assert anonymous_api("GET", ENDPOINT).status_code == 401
    assert request_api("GET", ENDPOINT).status_code == 403
    assert customer_get(first_token, "/orders").status_code == 403

    listing = customer_get(first_token, ENDPOINT, params={"limit": 1, "offset": 1, "customer_id": second_id})
    assert listing.status_code == 200
    assert listing.headers["cache-control"] == "no-store"
    assert listing.json()["total"] == 2
    assert [row["id"] for row in listing.json()["items"]] == [first["id"]]
    assert "customer_id" not in listing.json()["items"][0]
    assert [row["id"] for row in customer_get(second_token, ENDPOINT).json()["items"]] == [second["id"]]

    assert request_api("PATCH", "/products/1", json={"price": "21.00"}).status_code == 200
    detail = customer_get(first_token, f"{ENDPOINT}/{first['id']}")
    assert detail.status_code == 200
    assert detail.headers["cache-control"] == "no-store"
    assert detail.json()["total"] == "25.90"
    line = detail.json()["items"][0]
    assert line["product"] == {"name": "Product 1"}
    assert (line["unit_price"], line["quantity"]) == ("12.95", 2)

    missing = customer_get(first_token, f"{ENDPOINT}/999")
    for denied in (second, legacy):
        inaccessible = customer_get(first_token, f"{ENDPOINT}/{denied['id']}")
        assert inaccessible.status_code == missing.status_code == 404
        assert inaccessible.json() == missing.json()
        assert inaccessible.headers["cache-control"] == "no-store"
    assert customer_get(second_token, f"{ENDPOINT}/{first['id']}").status_code == 404

    admin_list = request_api("GET", "/orders").json()["items"]
    assert {order["id"]: order["customer_id"] for order in admin_list} == {
        first["id"]: first_id, another["id"]: first_id, second["id"]: second_id, legacy["id"]: None,
    }
    assert request_api("GET", f"/orders/{second['id']}").json()["customer_id"] == second_id


def test_seller_advances_customer_order_through_shipping(checkout_accounts, anonymous_api, request_api):
    _, token = checkout_accounts[0]
    created = submit(anonymous_api, token, uuid4(), [item()])
    assert created.status_code == 201
    order_id = created.json()["id"]
    status_url = f"/orders/{order_id}/status"
    cookies = {access.SESSION_COOKIE: token}
    headers = {access.CSRF_HEADER: access.csrf_token(token)}

    assert anonymous_api("PATCH", status_url, json={"status": "procured"}).status_code == 401
    assert anonymous_api("PATCH", status_url, json={"status": "procured"},
                         cookies=cookies, headers=headers).status_code == 403
    assert request_api("PATCH", status_url, json={"status": "procured"},
                       headers={access.CSRF_HEADER: ""}).status_code == 403
    assert request_api("PATCH", status_url, json={"status": "shipped"}).status_code == 409
    assert request_api("PATCH", status_url, json={"status": "completed"}).status_code == 422
    assert request_api("PATCH", "/orders/999/status", json={"status": "procured"}).status_code == 404

    for status in ("procured", "shipped"):
        updated = request_api("PATCH", status_url, json={"status": status})
        assert updated.status_code == 200
        assert updated.json()["status"] == status
        assert request_api("PATCH", status_url, json={"status": status}).json() == updated.json()
        customer_order = anonymous_api("GET", f"{ENDPOINT}/{order_id}", cookies=cookies).json()
        assert customer_order["status"] == status
        assert customer_order["items"][0]["unit_price"] == "12.95"
        filtered = request_api("GET", "/orders", params={"status": status}).json()
        assert filtered["total"] == 1
        assert filtered["items"][0]["id"] == order_id

    assert request_api("PATCH", status_url, json={"status": "procured"}).status_code == 409


def test_customer_registration_login_and_seller_identity(
    api_database, checkout_accounts, anonymous_api, request_api,
):
    data = {
        "email": "Shopper@EXAMPLE.test", "password": "a test buyer passphrase", "name": "測試買家",
        "national_id": "A100000000", "birth_date": "1990-01-02",
    }
    register = "/auth/customer/register"
    login = "/auth/customer/login"
    invalid = anonymous_api("POST", register, json=data | {"birth_date": "2999-01-01"})
    assert invalid.status_code == 422
    assert invalid.json()["detail"] == "請輸入有效且早於今天的出生年月日。"
    assert all(data[key] not in invalid.text for key in ("email", "password", "national_id"))
    assert anonymous_api("POST", register, json=data, headers={"Origin": "https://elsewhere.test"}).status_code == 403

    signed_up = anonymous_api("POST", register, json=data)
    assert signed_up.status_code == 201
    session = signed_up.json()
    assert session["customer_registered"]
    assert session["account"]["role"] == "customer"
    assert signed_up.headers["cache-control"] == "no-store"
    assert all(data[key] not in signed_up.text for key in ("password", "national_id", "birth_date"))
    with Session(api_database) as db:
        profile = db.get(CustomerProfile, session["account"]["id"])
        assert profile.email == data["email"].lower()
        assert profile.password_hash.startswith("scrypt-v1$")
        assert data["password"] not in profile.password_hash

    assert anonymous_api("POST", register, json=data).status_code == 409
    credentials = {key: data[key] for key in ("email", "password")}
    assert anonymous_api("POST", login, json=credentials | {"password": "incorrect"}).status_code == 401
    signed_in = anonymous_api("POST", login, json=credentials)
    assert signed_in.status_code == 200
    assert signed_in.json()["account"] == session["account"]
    token = signed_in.cookies[access.SESSION_COOKIE]
    response = submit(anonymous_api, token, uuid4(), [item()])
    assert response.status_code == 201
    order_id = response.json()["id"]

    seller_order = request_api("GET", "/orders").json()["items"][0]
    assert seller_order["customer_name"] == data["name"]
    assert set(seller_order).isdisjoint({"national_id", "birth_date", "password_hash", "email"})
    identity_url = f"/orders/{order_id}/customer"
    assert anonymous_api("GET", identity_url).status_code == 401
    assert anonymous_api("GET", identity_url, cookies={access.SESSION_COOKIE: token}).status_code == 403
    identity = request_api("GET", identity_url)
    assert identity.headers["cache-control"] == "no-store"
    assert identity.json() == {key: data[key] for key in ("name", "national_id", "birth_date")}


def test_legacy_customer_must_register_before_checkout(api_database, checkout_accounts, anonymous_api):
    with Session(api_database, expire_on_commit=False) as db, db.begin():
        account = Account()
        db.add(account)
        db.flush()
        account_id = account.id
        token = access.create_session(db, account)

    denied = submit(anonymous_api, token, uuid4(), [item()])
    assert denied.status_code == 403
    assert "註冊" in denied.json()["detail"]
    registered = anonymous_api(
        "POST", "/auth/customer/register",
        json={
            "email": "legacy@example.test", "password": "another test passphrase", "name": "既有買家",
            "national_id": "A200000000", "birth_date": "1990-01-01",
        },
        cookies={access.SESSION_COOKIE: token},
        headers={access.CSRF_HEADER: access.csrf_token(token)},
    )
    assert registered.status_code == 201
    assert registered.json()["account"]["id"] == account_id
    assert registered.json()["customer_registered"]
    assert submit(anonymous_api, registered.cookies[access.SESSION_COOKIE], uuid4(), [item()]).status_code == 201


def test_checkout_busy_response_preserves_retry_contract(checkout_accounts, anonymous_api, monkeypatch):
    def busy(*args):
        raise checkout.CheckoutBusyError("Checkout is busy. Retry using the same idempotency key")

    monkeypatch.setattr(checkout, "submit_order", busy)
    _, token = checkout_accounts[0]
    assert submit(anonymous_api, token, uuid4(), [item()]).status_code == 503
