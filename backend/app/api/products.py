from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from backend.app.api.product_images import ImageDirectory
from backend.app.db import DbSession
from backend.app.models import Product, ProductCategory
from backend.app.schemas.common import Page, PositiveId
from backend.app.schemas.product import (
    ProductAdminListItem, ProductAdminRead, ProductCategoryCreate, ProductCategoryRead, ProductCreate,
    ProductFilters, ProductUpdate,
)
from backend.app.services import products

router = APIRouter(prefix="/products", tags=["Products"])
categories_router = APIRouter(prefix="/product-categories", tags=["Product categories"])


@router.post("", response_model=ProductAdminRead, status_code=status.HTTP_201_CREATED)
def create_product(data: ProductCreate, session: DbSession) -> Product:
    return products.create_product(session, data)


@router.get("", response_model=Page[ProductAdminListItem])
def list_products(
    filters: Annotated[ProductFilters, Query()], session: DbSession, response: Response,
) -> Page[ProductAdminListItem]:
    response.headers["Cache-Control"] = "no-store"
    items, total = products.list_products(session, filters)
    return Page[ProductAdminListItem](items=items, total=total, limit=filters.limit, offset=filters.offset)


@router.get("/{product_id}", response_model=ProductAdminRead)
def get_product(product_id: PositiveId, session: DbSession) -> Product:
    return products.get_product(session, product_id)


@router.patch("/{product_id}", response_model=ProductAdminRead)
def update_product(product_id: PositiveId, changes: ProductUpdate, session: DbSession) -> Product:
    return products.update_product(session, product_id, changes)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: PositiveId, session: DbSession, directory: ImageDirectory) -> Response:
    products.delete_product(session, directory, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@categories_router.get("", response_model=list[ProductCategoryRead])
def list_categories(session: DbSession) -> list[ProductCategory]:
    return products.list_categories(session)


@categories_router.post("", response_model=ProductCategoryRead, status_code=status.HTTP_201_CREATED)
def create_category(data: ProductCategoryCreate, session: DbSession) -> ProductCategory:
    return products.create_category(session, data)
