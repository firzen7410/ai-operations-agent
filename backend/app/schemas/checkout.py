from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.schemas.common import Money, PositiveId
from backend.app.schemas.order import OrderItemCreate, OrderSummary


class CheckoutItemCreate(OrderItemCreate):
    expected_unit_price: Money


class CheckoutCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[CheckoutItemCreate] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_unique_products(self) -> Self:
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Each product may appear only once per order")
        return self


class PriceChange(BaseModel):
    product_id: PositiveId
    current_unit_price: Money


class CheckoutItemRead(OrderItemCreate):
    model_config = ConfigDict(from_attributes=True)

    unit_price: Money


class CheckoutRead(OrderSummary):
    total: Decimal
    items: list[CheckoutItemRead]
