from typing import Annotated

from fastapi import APIRouter, Query, Response

from backend.app.api.product_images import public_router as public_images_router
from backend.app.db import DbSession
from backend.app.models import ProductCategory
from backend.app.schemas.common import Page, PositiveId
from backend.app.schemas.product import ProductCategoryRead
from backend.app.schemas.shop import ShopProduct, ShopProductDetail, ShopProductFilters
from backend.app.services import shop

router = APIRouter(tags=["Shop"])
router.include_router(public_images_router)


@router.get("/shop/products", response_model=Page[ShopProduct])
def list_products(
    filters: Annotated[ShopProductFilters, Query()], session: DbSession, response: Response,
) -> Page[ShopProduct]:
    response.headers["Cache-Control"] = "no-store"
    return shop.list_products(session, filters)


@router.get("/shop/products/{product_id}", response_model=ShopProductDetail)
def product_detail(product_id: PositiveId, session: DbSession, response: Response) -> ShopProductDetail:
    response.headers["Cache-Control"] = "no-store"
    return shop.product_detail(session, product_id)


@router.get("/shop/categories", response_model=list[ProductCategoryRead])
def list_categories(session: DbSession, response: Response) -> list[ProductCategory]:
    response.headers["Cache-Control"] = "no-store"
    return shop.list_categories(session)
