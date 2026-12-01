import sqlite3
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, selectinload

from backend.app.models import Account, AccountRole, FulfillmentType, Order, OrderItem, OrderStatus, Product, utc_now
from backend.app.schemas.checkout import CheckoutCreate, PriceChange
from backend.app.services.errors import ConflictError, NotFoundError
from backend.app.services.orders import store_order
from backend.app.services.product_publication import public_visibility


class PriceChangedError(ConflictError):
    def __init__(self, changes: list[PriceChange]) -> None:
        super().__init__("Product prices changed. Confirm the current prices and submit again")
        self.changes = changes


class CheckoutBusyError(Exception):
    pass


def lock_checkout(session: Session, customer_id: int) -> None:
    customer = (Account.id == customer_id, Account.role == AccountRole.CUSTOMER)
    try:
        if session.get_bind().dialect.name == "sqlite":
            # SQLite reserves a writer transaction before reading the order and products.
            account_id = session.scalar(
                update(Account).where(*customer).values(role=Account.role).returning(Account.id)
            )
        else:
            account_id = session.scalar(select(Account.id).where(*customer).with_for_update())
    except OperationalError as exc:
        if getattr(exc.orig, "sqlite_errorcode", 0) & 0xFF != sqlite3.SQLITE_BUSY:
            raise
        raise CheckoutBusyError("Checkout is busy. Retry using the same idempotency key") from None
    if account_id is None:
        raise ConflictError("Customer account changed during checkout")


def submit_order(
    session: Session, customer_id: int, checkout_key: UUID, data: CheckoutCreate,
) -> tuple[Order, bool]:
    lock_checkout(session, customer_id)
    previous = session.scalar(
        select(Order)
        .where(Order.customer_id == customer_id, Order.checkout_key == checkout_key)
        .options(selectinload(Order.items))
    )
    requested = {
        item.product_id: (item.quantity, int(item.expected_unit_price * 100))
        for item in data.items
    }
    if previous is not None:
        original = {item.product_id: (item.quantity, item.unit_price_cents) for item in previous.items}
        if original != requested:
            raise ConflictError("Idempotency key was already used for a different order")
        return previous, False

    products = {
        product.id: product
        for product in session.scalars(
            select(Product)
            .where(Product.id.in_(requested), *public_visibility())
            .order_by(Product.id)
            .with_for_update(read=True)
        )
    }
    if len(products) != len(requested):
        raise NotFoundError("One or more products are unavailable")
    if any(product.fulfillment_type != FulfillmentType.PROCUREMENT for product in products.values()):
        raise ConflictError("Checkout currently accepts procurement products only")
    if any(not product.accepts_orders for product in products.values()):
        raise ConflictError("One or more products have stopped accepting orders")

    changes = [
        PriceChange(product_id=product_id, current_unit_price=products[product_id].price)
        for product_id, (_, expected_cents) in requested.items()
        if products[product_id].price_cents != expected_cents
    ]
    if changes:
        raise PriceChangedError(changes)

    order = Order(
        customer_id=customer_id,
        checkout_key=checkout_key,
        ordered_at=utc_now(),
        status=OrderStatus.PENDING,
        items=[
            OrderItem(product=products[item.product_id], quantity=item.quantity,
                      unit_price_cents=products[item.product_id].price_cents)
            for item in data.items
        ],
    )
    return store_order(session, order), True
