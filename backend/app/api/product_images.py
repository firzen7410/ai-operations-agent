from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from backend.app.db import DbSession
from backend.app.models import Product, ProductImage
from backend.app.schemas.common import PositiveId
from backend.app.schemas.product import ProductAdminRead, ProductImageRead, ProductPublicationUpdate
from backend.app.services import product_publication as publication, products

admin_router = APIRouter(prefix="/products", tags=["Product publication"])
public_router = APIRouter(prefix="/shop/products", tags=["Shop"])


def image_directory(request: Request) -> Path:
    return request.app.state.settings.product_image_dir


ImageDirectory = Annotated[Path, Depends(image_directory)]


async def image_body(request: Request) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > publication.MAX_IMAGE_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Maximum image size is 5 MiB")
        data.extend(chunk)
    return bytes(data)


@admin_router.get("/{product_id}/images", response_model=list[ProductImageRead])
def list_images(product_id: PositiveId, session: DbSession) -> list[ProductImage]:
    products.get_product(session, product_id)
    return publication.list_images(session, product_id)


@admin_router.post(
    "/{product_id}/images", response_model=ProductImageRead, status_code=status.HTTP_201_CREATED,
    openapi_extra={"requestBody": {"required": True, "content": {
        "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
    }}},
)
def upload_image(
    product_id: PositiveId, session: DbSession, directory: ImageDirectory,
    data: Annotated[bytes, Depends(image_body)],
) -> ProductImage:
    try:
        return publication.upload_image(session, directory, product_id, data)
    except publication.InvalidImageError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None


@admin_router.delete("/{product_id}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_image(
    product_id: PositiveId, image_id: UUID, session: DbSession, directory: ImageDirectory,
) -> None:
    publication.delete_image(session, directory, product_id, image_id)


@admin_router.patch("/{product_id}/images/{image_id}/cover", status_code=status.HTTP_204_NO_CONTENT)
def set_cover(product_id: PositiveId, image_id: UUID, session: DbSession, directory: ImageDirectory) -> None:
    publication.set_cover(session, directory, product_id, image_id)


@admin_router.patch("/{product_id}/publication", response_model=ProductAdminRead)
def set_publication(
    product_id: PositiveId, data: ProductPublicationUpdate, session: DbSession, directory: ImageDirectory,
) -> Product:
    return publication.set_publication(session, directory, product_id, data.publication_status)


IMAGE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


@admin_router.get("/{product_id}/images/{image_id}", response_class=Response)
def admin_image(
    product_id: PositiveId, image_id: UUID, session: DbSession, directory: ImageDirectory,
) -> Response:
    data = publication.read_image(session, directory, product_id, image_id, public=False)
    return Response(data, media_type="image/webp", headers=IMAGE_HEADERS)


@public_router.get("/{product_id}/images/{image_id}", response_class=Response)
def public_image(
    product_id: PositiveId, image_id: UUID, session: DbSession, directory: ImageDirectory,
) -> Response:
    data = publication.read_image(session, directory, product_id, image_id, public=True)
    return Response(data, media_type="image/webp", headers=IMAGE_HEADERS)
