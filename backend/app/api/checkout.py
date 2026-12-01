from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import UUID4

from backend.app.api.auth import require_customer_checkout
from backend.app.db import DbSession
from backend.app.models import Order
from backend.app.schemas.checkout import CheckoutCreate, CheckoutRead
from backend.app.services import checkout

router = APIRouter(prefix="/shop/orders", tags=["Shop"])


@router.post(
    "",
    response_model=CheckoutRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": CheckoutRead, "description": "Earlier order with the same idempotency key"},
        409: {"description": "Price, availability, or idempotency conflict"},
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
    except checkout.PriceChangedError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "price_changed",
                "message": str(exc),
                "items": [change.model_dump(mode="json") for change in exc.changes],
            },
            headers={"Cache-Control": "no-store"},
        ) from None
    response.headers["Cache-Control"] = "no-store"
    if not created:
        response.status_code = status.HTTP_200_OK
    return order
