from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import FulfillmentType, Product, ProductCategory, ProductImage
from backend.app.schemas.common import Page
from backend.app.schemas.product import ProductCategoryRead
from backend.app.schemas.shop import (
    InStockProduct, ProcurementProduct, ShopProduct, ShopProductDetail, ShopProductFilters,
)
from backend.app.services.errors import NotFoundError
from backend.app.services.product_publication import public_visibility


def public_product(
    product: Product, category: ProductCategory | None, cover_id: UUID | None,
) -> ShopProduct:
    fields = {
        "id": product.id,
        "name": product.name,
        "price": product.price,
        "category": ProductCategoryRead.model_validate(category) if category is not None else None,
        "cover_image_id": cover_id,
    }
    if product.fulfillment_type == FulfillmentType.IN_STOCK:
        return InStockProduct(**fields, stock=product.stock)
    return ProcurementProduct(**fields)


def list_products(session: Session, filters: ShopProductFilters) -> Page[ShopProduct]:
    conditions = (*public_visibility(), Product.fulfillment_type == filters.fulfillment_type)
    if filters.category_id is not None:
        conditions += (Product.category_id == filters.category_id,)

    cover_id = (
        select(ProductImage.id)
        .where(ProductImage.product_id == Product.id)
        .order_by(ProductImage.sort_order)
        .limit(1)
        .scalar_subquery()
    )
    page = (
        select(Product, ProductCategory, cover_id)
        .outerjoin(ProductCategory, Product.category_id == ProductCategory.id)
        .where(*conditions)
        .order_by(Product.id)
        .offset(filters.offset)
        .limit(filters.limit)
    )
    total = session.scalar(select(func.count()).select_from(Product).where(*conditions))
    items = [public_product(product, category, cover) for product, category, cover in session.execute(page)]
    return Page[ShopProduct](items=items, total=total or 0, limit=filters.limit, offset=filters.offset)


def product_detail(session: Session, product_id: int) -> ShopProductDetail:
    rows = session.execute(
        select(Product, ProductCategory, ProductImage.id)
        .outerjoin(ProductCategory, Product.category_id == ProductCategory.id)
        .outerjoin(ProductImage, ProductImage.product_id == Product.id)
        .where(Product.id == product_id, *public_visibility())
        .order_by(ProductImage.sort_order)
    ).all()
    if not rows:
        raise NotFoundError("Product not found")
    product, category, cover_id = rows[0]
    return ShopProductDetail(
        product=public_product(product, category, cover_id),
        image_ids=[image_id for _, _, image_id in rows if image_id is not None],
        can_order=product.fulfillment_type == FulfillmentType.PROCUREMENT and product.accepts_orders,
    )


def list_categories(session: Session) -> list[ProductCategory]:
    has_public_products = (
        select(Product.id).where(Product.category_id == ProductCategory.id, *public_visibility()).exists()
    )
    return list(session.scalars(
        select(ProductCategory).where(has_public_products).order_by(ProductCategory.name, ProductCategory.id)
    ))
