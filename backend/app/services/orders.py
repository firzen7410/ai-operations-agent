from decimal import Decimal

from sqlalchemy import BigInteger, and_, cast, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only, selectinload

from backend.app.models import Account, CustomerProfile, Order, OrderItem, OrderStatus, Product
from backend.app.schemas.common import Pagination
from backend.app.schemas.order import OrderCreate, OrderFilters
from backend.app.services.errors import ConflictError, NotFoundError, is_constraint_error

SELLER_STATUS_PREDECESSORS = {
    OrderStatus.PROCURED: OrderStatus.PENDING,
    OrderStatus.SHIPPED: OrderStatus.PROCURED,
}


def create_order(session: Session, data: OrderCreate) -> Order:
    ids = [item.product_id for item in data.items]
    products = {
        product.id: product
        for product in session.scalars(select(Product).where(Product.id.in_(ids)))
    }
    missing = [product_id for product_id in ids if product_id not in products]
    if missing:
        raise NotFoundError(f"Products not found: {', '.join(map(str, missing))}")

    order = Order(
        ordered_at=data.ordered_at.replace(tzinfo=None),
        status=data.status,
        items=[
            OrderItem(
                product=products[item.product_id],
                quantity=item.quantity,
                unit_price_cents=products[item.product_id].price_cents,
            )
            for item in data.items
        ],
    )
    return store_order(session, order)


def store_order(session: Session, order: Order) -> Order:
    session.add(order)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if is_constraint_error(
            exc, sqlite_code="SQLITE_CONSTRAINT_FOREIGNKEY", constraint="fk_order_items_product_id"
        ):
            raise ConflictError("A product was removed while creating the order") from exc
        raise
    return order


def list_orders(session: Session, filters: OrderFilters) -> tuple[list[Order], int, Decimal]:
    query = select(Order)
    if filters.start is not None:
        query = query.where(Order.ordered_at >= filters.start.replace(tzinfo=None))
    if filters.end is not None:
        query = query.where(Order.ordered_at < filters.end.replace(tzinfo=None))
    if filters.status is not None:
        query = query.where(Order.status == filters.status)
    if filters.product_id is not None or filters.product is not None:
        matching_orders = select(OrderItem.order_id)
        if filters.product_id is not None:
            matching_orders = matching_orders.where(OrderItem.product_id == filters.product_id)
        if filters.product is not None:
            matching_orders = matching_orders.join(OrderItem.product).where(
                or_(Product.sku == filters.product, Product.name.icontains(filters.product, autoescape=True))
            )
        query = query.where(Order.id.in_(matching_orders))

    matched = query.with_only_columns(Order.id, Order.status).subquery()
    total, revenue_cents = session.execute(
        select(
            func.count(func.distinct(matched.c.id)),
            func.sum(cast(OrderItem.unit_price_cents, BigInteger) * OrderItem.quantity),
        )
        .select_from(matched)
        .outerjoin(OrderItem, and_(
            OrderItem.order_id == matched.c.id,
            matched.c.status == OrderStatus.COMPLETED,
        ))
    ).one()
    page = (
        query.options(
            selectinload(Order.items).joinedload(OrderItem.product),
            selectinload(Order.customer).selectinload(Account.customer_profile).load_only(CustomerProfile.name),
        )
        .order_by(Order.ordered_at.desc(), Order.id.desc())
        .offset(filters.offset)
        .limit(filters.limit)
    )
    return list(session.scalars(page)), total, Decimal(revenue_cents or 0).scaleb(-2)


def get_order(session: Session, order_id: int) -> Order:
    order = session.get(Order, order_id, options=(selectinload(Order.items).joinedload(OrderItem.product),))
    if order is None:
        raise NotFoundError("Order not found")
    return order


def get_order_customer(session: Session, order_id: int) -> CustomerProfile:
    profile = session.scalar(
        select(CustomerProfile)
        .join(Order, Order.customer_id == CustomerProfile.account_id)
        .where(Order.id == order_id)
        .options(load_only(CustomerProfile.name, CustomerProfile.national_id, CustomerProfile.birth_date))
    )
    if profile is None:
        raise NotFoundError("這筆訂單沒有客戶基本資料。")
    return profile


def update_seller_status(session: Session, order_id: int, target: OrderStatus) -> Order:
    previous = SELLER_STATUS_PREDECESSORS.get(target)
    if previous is None:
        raise ConflictError("This status cannot be set by the seller")

    order = session.scalar(
        update(Order)
        .where(Order.id == order_id, Order.status == previous)
        .values(status=target)
        .returning(Order)
    )
    if order is not None:
        session.commit()
        return order

    current = session.get(Order, order_id)
    if current is None:
        raise NotFoundError("Order not found")
    if current.status != target:
        raise ConflictError("Order status no longer allows this transition")
    return current


def list_customer_orders(
    session: Session, customer_id: int, page: Pagination,
) -> tuple[list[Order], int]:
    owned = select(Order).where(Order.customer_id == customer_id)
    total = session.scalar(select(func.count()).select_from(owned.subquery()))
    items = session.scalars(
        owned.options(selectinload(Order.items))
        .order_by(Order.ordered_at.desc(), Order.id.desc())
        .offset(page.offset)
        .limit(page.limit)
    )
    return list(items), total or 0


def get_customer_order(session: Session, customer_id: int, order_id: int) -> Order | None:
    return session.scalar(
        select(Order)
        .where(Order.customer_id == customer_id, Order.id == order_id)
        .options(selectinload(Order.items).joinedload(OrderItem.product))
    )
