from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.models import FulfillmentType
from backend.app.schemas.common import Money, Pagination, PositiveId
from backend.app.schemas.product import ProductCategoryRead


class ShopProductFilters(Pagination):
    fulfillment_type: FulfillmentType | Literal["all"] = FulfillmentType.PROCUREMENT
    category_id: PositiveId | None = None


class ShopProductSummary(BaseModel):
    id: PositiveId
    name: str
    price: Money
    category: ProductCategoryRead | None
    cover_image_id: UUID | None


class ProcurementProduct(ShopProductSummary):
    fulfillment_type: Literal[FulfillmentType.PROCUREMENT] = FulfillmentType.PROCUREMENT


class InStockProduct(ShopProductSummary):
    fulfillment_type: Literal[FulfillmentType.IN_STOCK] = FulfillmentType.IN_STOCK
    stock: PositiveId


ShopProduct = Annotated[ProcurementProduct | InStockProduct, Field(discriminator="fulfillment_type")]


class ShopProductDetail(BaseModel):
    product: ShopProduct
    image_ids: list[UUID]
    can_order: bool
