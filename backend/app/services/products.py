from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, with_expression

from backend.app.models import Product, ProductCategory
from backend.app.schemas.product import ProductCategoryCreate, ProductCreate, ProductFilters, ProductUpdate
from backend.app.services import product_publication as publication
from backend.app.services.errors import ConflictError, NotFoundError, is_constraint_error


def get_product(session: Session, product_id: int) -> Product:
    product = session.get(Product, product_id)
    if product is None:
        raise NotFoundError("Product not found")
    return product


def list_products(session: Session, filters: ProductFilters) -> tuple[list[Product], int]:
    query = select(Product)
    if filters.name is not None:
        query = query.where(Product.name.icontains(filters.name, autoescape=True))
    if filters.sku is not None:
        query = query.where(Product.sku == filters.sku)
    if filters.min_stock is not None:
        query = query.where(Product.stock >= filters.min_stock)
    if filters.max_stock is not None:
        query = query.where(Product.stock <= filters.max_stock)
    if filters.stock_below is not None:
        query = query.where(Product.stock < filters.stock_below)
    if filters.min_price is not None:
        query = query.where(Product.price_cents >= int(filters.min_price * 100))
    if filters.max_price is not None:
        query = query.where(Product.price_cents <= int(filters.max_price * 100))
    if filters.fulfillment_type is not None:
        query = query.where(Product.fulfillment_type == filters.fulfillment_type)
    if filters.accepts_orders is not None:
        query = query.where(Product.accepts_orders == filters.accepts_orders)
    if filters.listing_status is not None:
        query = query.where(Product.listing_status == filters.listing_status)

    total = session.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    page = (
        query.options(with_expression(Product.cover_image_id, publication.cover_image_id()))
        .order_by(Product.id)
        .offset(filters.offset)
        .limit(filters.limit)
    )
    return list(session.scalars(page)), total or 0


def save_product(session: Session, product: Product) -> Product:
    session.add(product)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if is_constraint_error(exc, sqlite_code="SQLITE_CONSTRAINT_UNIQUE", constraint="uq_products_sku"):
            raise ConflictError("SKU already exists") from exc
        if is_constraint_error(
            exc, sqlite_code="SQLITE_CONSTRAINT_FOREIGNKEY", constraint="fk_products_category_id"
        ):
            raise NotFoundError("Product category not found") from exc
        raise
    return product


def create_product(session: Session, data: ProductCreate) -> Product:
    product = Product(
        sku=data.sku, name=data.name, price_cents=int(data.price * 100), stock=data.stock,
        category_id=data.category_id, fulfillment_type=data.fulfillment_type, accepts_orders=data.accepts_orders,
    )
    return save_product(session, product)


def update_product(session: Session, product_id: int, changes: ProductUpdate) -> Product:
    product = get_product(session, product_id)
    if "sku" in changes:
        product.sku = changes["sku"]
    if "name" in changes:
        product.name = changes["name"]
    if "price" in changes:
        product.price_cents = int(changes["price"] * 100)
    if "stock" in changes:
        product.stock = changes["stock"]
    if "category_id" in changes:
        product.category_id = changes["category_id"]
    if "fulfillment_type" in changes:
        product.fulfillment_type = changes["fulfillment_type"]
    if "accepts_orders" in changes:
        product.accepts_orders = changes["accepts_orders"]
    return save_product(session, product)


def delete_product(session: Session, directory: Path, product_id: int) -> None:
    product = publication.lock_product(session, product_id)
    images = [image.id for image in publication.list_images(session, product_id)]
    session.delete(product)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if is_constraint_error(
            exc, sqlite_code="SQLITE_CONSTRAINT_FOREIGNKEY", constraint="fk_order_items_product_id"
        ):
            raise ConflictError("Product is referenced by an order") from exc
        raise
    for image_id in images:
        try:
            publication.remove_image_file(directory, product_id, image_id)
        except publication.ImageStorageError:
            # The deletion is committed and the orphan file cannot be served.
            continue


def list_categories(session: Session) -> list[ProductCategory]:
    return list(session.scalars(select(ProductCategory).order_by(ProductCategory.name, ProductCategory.id)))


def create_category(session: Session, data: ProductCategoryCreate) -> ProductCategory:
    category = ProductCategory(name=data.name)
    session.add(category)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if is_constraint_error(
            exc, sqlite_code="SQLITE_CONSTRAINT_UNIQUE", constraint="uq_product_categories_name"
        ):
            raise ConflictError("Product category already exists") from exc
        raise
    return category
