import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.models import Account, Order, OrderItem, Product
from backend.app.services import account_access as access

ENDPOINT = "/shop/orders"


def item(product_id=1, quantity=2, expected_unit_price="12.95"):
    return {"product_id": product_id, "quantity": quantity, "expected_unit_price": expected_unit_price}


@pytest.fixture
def checkout_accounts(api_database):
    with Session(api_database, expire_on_commit=False) as session, session.begin():
        first, second = Account(), Account()
        session.add_all([first, second])
        session.flush()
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
    sales = request_api("GET", "/sales/summary", params={
        "start": before.isoformat(), "end": (before + timedelta(days=1)).isoformat(),
    }).json()
    assert sales["revenue"] == "0.00"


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
