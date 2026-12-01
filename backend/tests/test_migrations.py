from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import DateTime, MetaData, Table, bindparam, inspect, select, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from backend.app.config import PROJECT_ROOT
from backend.app.db import Base, build_engine
from backend.app.models import (
    AgentRun, Order, OrderItem, OrderStatus, Product, ProductCategory, StockAdjustmentProposal,
    ToolExecution, utc_now,
)
from backend.scripts.init_db import CORE_TABLES, LegacySchemaError, initialize_database

HEAD = "0012_shop_orders"
RUN_ID = UUID("a0a872de-3046-4259-81a8-47ea6eec9701")
PROPOSAL_ID = UUID("e49bafbc-e552-4bf3-90f8-92db78c371a6")


@pytest.fixture
def migration_db(tmp_path, monkeypatch):
    url = URL.create("sqlite", database=str(tmp_path / "migration.db")).render_as_string()
    monkeypatch.setenv("DATABASE_URL", url)
    engine = build_engine(url)
    try:
        yield engine
    finally:
        engine.dispose()


def test_migrate_empty_database(migration_db):
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    assert set(inspect(migration_db).get_table_names()) == {
        *Base.metadata.tables, "alembic_version",
    }
    assert initialize_database(migration_db) == HEAD
    command.check(config)


def insert_historical_product(session):
    products = Table("products", MetaData(), autoload_with=session.connection())
    session.execute(products.insert().values(
        id=1, sku="LEGACY", name="舊商品", price_cents=990, stock=8,
        created_at=utc_now(), updated_at=utc_now(),
    ))


@pytest.mark.parametrize("has_agent_tables", [False, True])
def test_adopt_legacy_database_and_preserve_data(migration_db, has_agent_tables):
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "0002_agent_audit" if has_agent_tables else "0001_operations")
    with migration_db.begin() as connection:
        connection.exec_driver_sql("DROP TABLE alembic_version")
    with Session(migration_db) as session, session.begin():
        insert_historical_product(session)
        orders = Table("orders", MetaData(), autoload_with=session.connection())
        session.execute(orders.insert().values(
            id=1, status="completed", ordered_at=utc_now(), created_at=utc_now(),
        ))
        session.add(OrderItem(order_id=1, product_id=1, quantity=3, unit_price_cents=990))
        if has_agent_tables:
            insert_historical_run(session, "查庫存", "completed", "已查詢")
            session.execute(
                text(
                    "INSERT INTO tool_executions "
                    "(run_id, tool_name, arguments, result, status, created_at) "
                    "VALUES (:run_id, 'get_low_stock_products', NULL, :result, 'success', :created_at)"
                ).bindparams(bindparam("created_at", type_=DateTime())),
                {"run_id": RUN_ID.hex, "created_at": utc_now(), "result": '{"total": 1}'},
            )

    assert initialize_database(migration_db) == HEAD
    assert initialize_database(migration_db) == HEAD

    with Session(migration_db) as session:
        product = session.get(Product, 1)
        assert (product.sku, product.stock, product.price_cents) == ("LEGACY", 8, 990)
        assert (product.category_id, product.fulfillment_type, product.accepts_orders) == (
            None, "procurement", False,
        )
        assert product.publication_status == "draft"
        order = session.get(Order, 1)
        assert order.customer_id is None and order.checkout_key is None
        assert order.items[0].quantity == 3
        assert order.items[0].unit_price_cents == 990
        run = session.get(AgentRun, RUN_ID)
        if has_agent_tables:
            assert run.response == "已查詢"
            assert run.provider is None
            assert run.tool_executions[0].result == {"total": 1}
            assert run.tool_executions[0].duration_ms is None
        else:
            assert run is None
            assert session.scalar(select(ToolExecution)) is None


def insert_historical_run(session, message, status="running", response=None):
    session.execute(
        text("INSERT INTO agent_runs (id, user_message, status, response, created_at) "
             "VALUES (:id, :message, :status, :response, :created_at)")
        .bindparams(bindparam("created_at", type_=DateTime())),
        {"id": RUN_ID.hex, "message": message, "status": status, "response": response, "created_at": utc_now()},
    )


def test_upgrade_existing_revision_preserves_agent_history(migration_db):
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "0002_agent_audit")
    with Session(migration_db) as session, session.begin():
        insert_historical_run(session, "查庫存")

    command.upgrade(config, "head")

    assert "stock_adjustment_proposals" in inspect(migration_db).get_table_names()
    with Session(migration_db) as session:
        saved = session.get(AgentRun, RUN_ID)
        assert saved.user_message == "查庫存"
        assert session.scalars(
            select(StockAdjustmentProposal).where(StockAdjustmentProposal.run_id == RUN_ID)
        ).all() == []


def test_review_migration_preserves_existing_pending_proposals(migration_db):
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "0003_stock_adjustment")
    with Session(migration_db) as session, session.begin():
        insert_historical_run(session, "調整庫存")
        insert_historical_product(session)
    with migration_db.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO stock_adjustment_proposals "
                "(id, run_id, product_id, sku, product_name, current_stock, target_stock, "
                "status, created_at) VALUES "
                "(:id, :run_id, 1, 'LEGACY', 'Old product', 8, 30, 'pending', :created_at)"
            ).bindparams(bindparam("created_at", type_=DateTime())),
            {"id": PROPOSAL_ID.hex, "run_id": RUN_ID.hex, "created_at": utc_now()},
        )

    command.upgrade(config, "head")

    with Session(migration_db) as session:
        stored = session.get(StockAdjustmentProposal, PROPOSAL_ID)
        assert stored.run_id == RUN_ID
        assert stored.status == "pending"
        assert stored.reviewed_at is None
        assert (stored.current_stock, stored.target_stock) == (8, 30)
        assert session.get(Product, 1).stock == 8


def create_unversioned_core_schema(migration_db):
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "0001_operations")
    with migration_db.begin() as connection:
        connection.exec_driver_sql("DROP TABLE alembic_version")


def test_reject_drifted_legacy_schema_without_stamping(migration_db):
    create_unversioned_core_schema(migration_db)
    with migration_db.begin() as conn:
        conn.exec_driver_sql("DROP INDEX ix_products_stock")

    with pytest.raises(LegacySchemaError, match="products.*differs"):
        initialize_database(migration_db)

    assert set(inspect(migration_db).get_table_names()) == CORE_TABLES


def test_reject_unrecognized_schema_without_migrating(migration_db):
    with migration_db.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")

    with pytest.raises(LegacySchemaError, match="Unrecognized"):
        initialize_database(migration_db)

    assert inspect(migration_db).get_table_names() == ["unrelated"]


def test_failed_legacy_upgrade_rolls_back_tables_and_revision(migration_db, monkeypatch):
    create_unversioned_core_schema(migration_db)
    upgrade = command.upgrade

    def fail_after_upgrade(config, revision):
        upgrade(config, revision)
        if config.attributes["connection"].engine is migration_db:
            raise RuntimeError("Simulated migration failure")

    monkeypatch.setattr(command, "upgrade", fail_after_upgrade)

    with pytest.raises(RuntimeError, match="Simulated migration failure"):
        initialize_database(migration_db)

    assert set(inspect(migration_db).get_table_names()) == CORE_TABLES


def test_product_management_downgrade_preserves_historical_order_items(migration_db):
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    with Session(migration_db) as session, session.begin():
        category = ProductCategory(name="Kitchen")
        session.add(category)
        session.flush()
        product = Product(sku="LEGACY", name="Filter", stock=8, price_cents=990, category_id=category.id)
        session.add(product)
        session.flush()
        session.add(Order(
            status=OrderStatus.COMPLETED, ordered_at=utc_now(),
            items=[OrderItem(product_id=product.id, quantity=3, unit_price_cents=990)],
        ))

    command.downgrade(config, "0009_account_access")
    assert "product_categories" not in inspect(migration_db).get_table_names()
    command.upgrade(config, "head")

    with Session(migration_db) as session:
        item = session.scalar(select(OrderItem))
        assert (item.quantity, item.unit_price_cents, item.product.stock, item.product.category_id) == (
            3, 990, 8, None,
        )
