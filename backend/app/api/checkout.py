from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import UUID4

from backend.app.api.auth import require_customer, require_customer_checkout
from backend.app.db import DbSession
from backend.app.models import Order
from backend.app.schemas.checkout import CheckoutCreate, CheckoutRead
from backend.app.schemas.common import Page, Pagination, PositiveId
from backend.app.schemas.order import CustomerOrderRead, CustomerOrderSummary
from backend.app.services import checkout, orders

router = APIRouter(prefix="/shop/orders", tags=["Shop"])
CustomerId = Annotated[int, Depends(require_customer)]
PRIVATE_HEADERS = {"Cache-Control": "no-store"}


@router.post(
    "",
    response_model=CheckoutRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": CheckoutRead, "description": "Earlier order with the same idempotency key"},
        409: {"description": "Price, availability, or idempotency conflict"},
        503: {"description": "Checkout busy; retry the same request"},
    },
)
def submit_order(
    data: CheckoutCreate,
    session: DbSession,
    response: Response,
    customer_id: Annotated[int, Depends(require_customer_checkout)],
    checkout_key: Annotated[UUID4, Header(alias="Idempotency-Key")],
) -> Order:
    try:
        order, created = checkout.submit_order(session, customer_id, checkout_key, data)
    except checkout.CheckoutBusyError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc), headers=PRIVATE_HEADERS) from None
    except checkout.PriceChangedError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "price_changed",
                "message": str(exc),
                "items": [change.model_dump(mode="json") for change in exc.changes],
            },
            headers=PRIVATE_HEADERS,
        ) from None
    response.headers["Cache-Control"] = "no-store"
    if not created:
        response.status_code = status.HTTP_200_OK
    return order


@router.get("", response_model=Page[CustomerOrderSummary])
def list_customer_orders(
    page: Annotated[Pagination, Query()], session: DbSession, customer_id: CustomerId, response: Response,
) -> Page[CustomerOrderSummary]:
    response.headers.update(PRIVATE_HEADERS)
    items, total = orders.list_customer_orders(session, customer_id, page)
    return Page[CustomerOrderSummary](items=items, total=total, limit=page.limit, offset=page.offset)


@router.get("/{order_id}", response_model=CustomerOrderRead)
def get_customer_order(
    order_id: PositiveId, session: DbSession, customer_id: CustomerId, response: Response,
) -> Order:
    order = orders.get_customer_order(session, customer_id, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found", headers=PRIVATE_HEADERS)
    response.headers.update(PRIVATE_HEADERS)
    return order
