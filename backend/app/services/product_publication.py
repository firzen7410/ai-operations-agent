import logging
import sqlite3
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

from PIL import Image, ImageOps
from sqlalchemy import or_, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.models import FulfillmentType, Product, ProductImage, PublicationStatus
from backend.app.services.errors import ConflictError, NotFoundError

logger = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MAX_PRODUCT_IMAGES = 10
INPUT_FORMATS = ("JPEG", "PNG", "WEBP")


class InvalidImageError(ValueError):
    pass


class ImageStorageError(Exception):
    pass


def normalize_image(data: bytes) -> bytes:
    try:
        with Image.open(BytesIO(data), formats=INPUT_FORMATS) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "is_animated", False):
                raise InvalidImageError("Upload a still image with at most 16 million pixels")
            with ImageOps.exif_transpose(image) as oriented:
                with oriented.convert("RGBA") as pixels:
                    output = BytesIO()
                    pixels.save(output, "WEBP", quality=90)
                    if output.tell() > MAX_IMAGE_BYTES:
                        raise InvalidImageError("Use a smaller image")
                    return output.getvalue()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        if isinstance(exc, InvalidImageError):
            raise
        raise InvalidImageError("Upload a valid JPEG, PNG, or WebP image") from None


def image_path(directory: Path, product_id: int, image_id: UUID) -> Path:
    return directory / f"{product_id}-{image_id.hex}.webp"


def lock_product(session: Session, product_id: int) -> Product:
    # The no-op write serializes publication and image changes, including on SQLite.
    try:
        locked = session.execute(
            update(Product)
            .where(Product.id == product_id)
            .values(publication_status=Product.publication_status, updated_at=Product.updated_at)
            .returning(Product)
        ).scalar_one_or_none()
    except OperationalError as exc:
        code = getattr(exc.orig, "sqlite_errorcode", 0)
        if code & 0xFF != sqlite3.SQLITE_BUSY:
            raise
        session.rollback()
        raise ConflictError("Product changed concurrently. Retry the operation") from None
    if locked is None:
        raise NotFoundError("Product not found")
    return locked


def list_images(session: Session, product_id: int) -> list[ProductImage]:
    return list(session.scalars(
        select(ProductImage).where(ProductImage.product_id == product_id).order_by(ProductImage.sort_order)
    ))


def cover_image_id():
    return (
        select(ProductImage.id)
        .where(ProductImage.product_id == Product.id)
        .order_by(ProductImage.sort_order)
        .limit(1)
        .correlate(Product)
        .scalar_subquery()
    )


def remove_image_file(directory: Path, product_id: int, image_id: UUID) -> None:
    try:
        image_path(directory, product_id, image_id).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove product image file for product %s image %s", product_id, image_id)
        raise ImageStorageError("Image file cleanup failed. Retry the removal") from None


def upload_image(session: Session, directory: Path, product_id: int, data: bytes) -> ProductImage:
    data = normalize_image(data)
    lock_product(session, product_id)
    images = list_images(session, product_id)
    if len(images) >= MAX_PRODUCT_IMAGES:
        raise ConflictError("A product can have at most 10 images")
    image = ProductImage(id=uuid4(), product_id=product_id, sort_order=images[-1].sort_order + 1 if images else 0)
    path = image_path(directory, product_id, image.id)
    created = False
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            created = True
            output.write(data)
        session.add(image)
        session.commit()
    except Exception as exc:
        session.rollback()
        if created:
            try:
                remove_image_file(directory, product_id, image.id)
            except ImageStorageError:
                pass
        if isinstance(exc, OSError):
            raise ImageStorageError("Could not store the product image") from None
        raise
    return image


def check_cover(directory: Path, images: list[ProductImage]) -> None:
    if not images or not image_path(directory, images[0].product_id, images[0].id).is_file():
        raise ConflictError("An uploaded cover image is required for publication")


def set_publication(
    session: Session, directory: Path, product_id: int, status: PublicationStatus,
) -> Product:
    product = lock_product(session, product_id)
    if status == PublicationStatus.PUBLISHED:
        check_cover(directory, list_images(session, product_id))
        product.has_been_published = True
    elif product.publication_status == PublicationStatus.PUBLISHED:
        product.has_been_published = True
    product.publication_status = status
    session.commit()
    return product


def set_cover(session: Session, directory: Path, product_id: int, image_id: UUID) -> None:
    lock_product(session, product_id)
    images = list_images(session, product_id)
    selected = next((image for image in images if image.id == image_id), None)
    if selected is None:
        raise NotFoundError("Product image not found")
    check_cover(directory, [selected])
    cover = images[0]
    if selected.id != cover.id:
        cover_position, selected_position = cover.sort_order, selected.sort_order
        # Free both positions before swapping them under the product lock.
        selected.sort_order = images[-1].sort_order + 1
        session.flush()
        cover.sort_order = selected_position
        session.flush()
        selected.sort_order = cover_position
    session.commit()


def delete_image(session: Session, directory: Path, product_id: int, image_id: UUID) -> None:
    product = lock_product(session, product_id)
    images = list_images(session, product_id)
    image = next((item for item in images if item.id == image_id), None)
    if image is not None:
        if product.publication_status == PublicationStatus.PUBLISHED:
            remaining = [item for item in images if item.id != image_id]
            if not remaining:
                raise ConflictError("Unpublish the product or upload a replacement before removing its cover")
            check_cover(directory, remaining)
        session.delete(image)
    session.commit()
    remove_image_file(directory, product_id, image_id)


def public_visibility():
    return (
        Product.publication_status == PublicationStatus.PUBLISHED,
        or_(Product.fulfillment_type == FulfillmentType.PROCUREMENT, Product.stock > 0),
    )


def read_image(session: Session, directory: Path, product_id: int, image_id: UUID, *, public: bool) -> bytes:
    query = select(ProductImage.id).where(ProductImage.id == image_id, ProductImage.product_id == product_id)
    if public:
        query = query.join(Product, Product.id == ProductImage.product_id).where(*public_visibility())
    if session.scalar(query) is None:
        raise NotFoundError("Product image not found")
    try:
        return image_path(directory, product_id, image_id).read_bytes()
    except FileNotFoundError:
        raise NotFoundError("Product image not found") from None
    except OSError:
        raise ImageStorageError("Could not read the product image") from None
