from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.models import OrderStatus
from backend.app.schemas.common import (
    InputTimestamp,
    Page,
    Pagination,
    PositiveId,
    UtcTimestamp,
    validate_date_range,
)
from backend.app.schemas.product import Name


class OrderItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: PositiveId
    quantity: Annotated[int, Field(strict=True, ge=1, le=10_000)]


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ordered_at: InputTimestamp
    status: OrderStatus
    items: list[OrderItemCreate] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_unique_products(self) -> Self:
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Each product may appear only once per order")
        return self


class OrderSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ordered_at: UtcTimestamp
    status: OrderStatus
    created_at: UtcTimestamp


class AdminOrderSummary(OrderSummary):
    customer_id: PositiveId | None


class OrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[OrderStatus.PROCURED, OrderStatus.SHIPPED]


class OrderProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    sku: str


class OrderItemSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    quantity: int
    product: OrderProductRead


class OrderItemRead(OrderItemSummary):
    order_id: int
    unit_price: Decimal


class OrderListItem(AdminOrderSummary):
    customer_name: str | None
    items: list[OrderItemSummary]


class OrderPage(Page[OrderListItem]):
    revenue: Decimal


class OrderRead(AdminOrderSummary):
    items: list[OrderItemRead]


class CustomerOrderSummary(OrderSummary):
    total: Decimal


class CustomerOrderProduct(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str


class CustomerOrderItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product: CustomerOrderProduct
    quantity: int
    unit_price: Decimal


class CustomerOrderRead(CustomerOrderSummary):
    items: list[CustomerOrderItem]


class OrderFilters(Pagination):
    status: OrderStatus | None = None
    start: InputTimestamp | None = None
    end: InputTimestamp | None = None
    product: Name | None = None
    product_id: PositiveId | None = None

    @model_validator(mode="after")
    def check_range(self) -> Self:
        validate_date_range(self.start, self.end)
        return self
