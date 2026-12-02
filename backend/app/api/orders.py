from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from backend.app.db import DbSession
from backend.app.models import CustomerProfile, Order
from backend.app.schemas.account import CustomerIdentity
from backend.app.schemas.common import PositiveId
from backend.app.schemas.order import AdminOrderSummary, OrderCreate, OrderFilters, OrderPage, OrderRead, OrderStatusUpdate
from backend.app.services import orders

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
def create_order(data: OrderCreate, session: DbSession) -> Order:
    return orders.create_order(session, data)


@router.get("", response_model=OrderPage)
def list_orders(filters: Annotated[OrderFilters, Query()], session: DbSession, response: Response) -> OrderPage:
    response.headers["Cache-Control"] = "no-store"
    items, total, revenue = orders.list_orders(session, filters)
    return OrderPage(items=items, total=total, revenue=revenue, limit=filters.limit, offset=filters.offset)


@router.get("/{order_id}", response_model=OrderRead)
def get_order(order_id: PositiveId, session: DbSession) -> Order:
    return orders.get_order(session, order_id)


@router.get("/{order_id}/customer", response_model=CustomerIdentity)
def get_order_customer(order_id: PositiveId, session: DbSession, response: Response) -> CustomerProfile:
    response.headers["Cache-Control"] = "no-store"
    return orders.get_order_customer(session, order_id)


@router.patch("/{order_id}/status", response_model=AdminOrderSummary)
def update_order_status(order_id: PositiveId, data: OrderStatusUpdate, session: DbSession) -> Order:
    if session.get_bind().dialect.name == "sqlite":
        # End the authentication read before SQLite starts the status write.
        session.rollback()
    return orders.update_seller_status(session, order_id, data.status)
