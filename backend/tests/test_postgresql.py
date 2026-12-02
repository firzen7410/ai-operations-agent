import asyncio
import os
from datetime import date
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema

from backend.app.config import Settings
from backend.app.db import Base, build_engine, get_session
from backend.app.main import app
from backend.app.models import Account, AccountRole, CustomerProfile, Product
from backend.app.schemas.checkout import CheckoutCreate
from backend.app.services import account_access as access, checkout
from backend.scripts.init_db import migration_config

START = "2026-11-01T00:00:00Z"


@pytest.fixture
def postgres_connection():
    database_url = os.environ.get("TEST_POSTGRES_URL")
    if not database_url:
        pytest.skip("Set TEST_POSTGRES_URL to run PostgreSQL integration tests.")
    if make_url(database_url).drivername != "postgresql+psycopg":
        pytest.fail("TEST_POSTGRES_URL must use the postgresql+psycopg dialect.")

    schema = f"test_operations_{uuid4().hex}"
    engine = build_engine(database_url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.execute(CreateSchema(schema))
                connection.execute(
                    text("SELECT set_config('search_path', :schema, true)"), {"schema": schema}
                )
                command.upgrade(migration_config(connection), "head")
                yield connection
            finally:
                transaction.rollback()

            # Rollback must also remove the schema created for this test.
            assert not inspect(connection).has_schema(schema)
    finally:
        engine.dispose()


def test_postgresql_migrations_match_models(postgres_connection):
    config = migration_config(postgres_connection)
    actual = MigrationContext.configure(postgres_connection).get_current_revision()
    assert actual == ScriptDirectory.from_config(config).get_current_head()
    assert set(inspect(postgres_connection).get_table_names()) == {
        *Base.metadata.tables, "alembic_version",
    }
    command.check(config)


def test_postgresql_checkout_and_idempotent_retry(postgres_connection):
    with Session(
        postgres_connection, expire_on_commit=False, join_transaction_mode="create_savepoint",
    ) as session:
        customer = Account()
        product = Product(
            sku="PG-CHECKOUT", name="Test product", price_cents=1295, stock=0,
            publication_status="published", accepts_orders=True,
        )
        session.add_all([customer, product])
        session.commit()
        key = uuid4()
        data = CheckoutCreate.model_validate({
            "items": [{"product_id": product.id, "quantity": 2, "expected_unit_price": "12.95"}],
        })
        saved, created = checkout.submit_order(session, customer.id, key, data)
        repeated, created_again = checkout.submit_order(session, customer.id, key, data)
        assert created and not created_again
        assert repeated.id == saved.id
        assert repeated.total == Decimal("25.90")


def test_postgresql_customer_registration_and_login(postgres_connection, monkeypatch):
    def session_override():
        with Session(postgres_connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    monkeypatch.setattr(app.state, "settings", Settings(), raising=False)
    credentials = {"email": "buyer@example.test", "password": "a test buyer passphrase"}

    async def exercise_api():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://localhost") as client:
            response = await client.post("/auth/customer/register", json=credentials | {
                "name": "測試客戶", "national_id": "A100000000", "birth_date": "1990-01-02",
            })
            assert response.status_code == 201, response.json().get("detail")
            account_id = response.json()["account"]["id"]
            client.cookies.clear()
            signed_in = await client.post("/auth/customer/login", json=credentials)
            assert signed_in.status_code == 200
            assert signed_in.json()["account"]["id"] == account_id
            assert (await client.get("/auth/session")).json()["customer_registered"]
            return account_id

    account_id = asyncio.run(exercise_api())
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as session:
        profile = session.get(CustomerProfile, account_id)
        assert profile is not None
        assert profile.email == credentials["email"]
        assert profile.birth_date == date(1990, 1, 2)


def test_postgresql_product_and_order_api(postgres_connection, monkeypatch, tmp_path):
    def session_override():
        with Session(
            postgres_connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    monkeypatch.setattr(app.state, "settings", Settings(product_image_dir=tmp_path), raising=False)
    with Session(
        postgres_connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    ) as session, session.begin():
        admin = Account(role=AccountRole.ADMIN)
        session.add(admin)
        session.flush()
        token = access.create_session(session, admin)

    async def exercise_api():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
            cookies={access.SESSION_COOKIE: token},
            headers={access.CSRF_HEADER: access.csrf_token(token)},
        ) as client:
            product = {"sku": "PG-TEST", "name": "測試商品", "price": "9.90", "stock": 4}
            created = await client.post("/products", json=product)
            assert created.status_code == 201
            product_id = created.json()["id"]
            assert (await client.post("/products", json=product)).status_code == 409

            order = {
                "status": "completed",
                "ordered_at": START,
                "items": [{"product_id": product_id, "quantity": 31}],
            }
            created_order = await client.post("/orders", json=order)
            assert created_order.status_code == 201
            detail = await client.get(f"/orders/{created_order.json()['id']}")
            assert detail.json()["items"][0]["unit_price"] == "9.90"
            assert detail.json()["items"][0]["product"] == {"name": "測試商品", "sku": "PG-TEST"}
            order_matches = await client.get("/orders", params={"product": "PG-TEST"})
            assert order_matches.json()["total"] == 1
            assert order_matches.json()["items"][0]["items"][0]["product_id"] == product_id
            matched_page = await client.get("/orders", params={"product_id": product_id, "offset": 1})
            assert (matched_page.json()["total"], matched_page.json()["revenue"]) == (1, "306.90")
            assert matched_page.json()["items"] == []
            assert (await client.delete(f"/products/{product_id}")).status_code == 409
            for retired in ("/sales/summary", "/analytics/sales", "/agent/runs", "/forecasts", "/anomalies", "/reports"):
                assert (await client.get(retired)).status_code == 404

    asyncio.run(exercise_api())
