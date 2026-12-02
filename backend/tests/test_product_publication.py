from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import pytest
from PIL import Image
from sqlalchemy.orm import Session

from backend.app.models import Product, PublicationStatus
from backend.app.services import product_publication as publication
from backend.app.services.errors import ConflictError


def png(color="blue"):
    output = BytesIO()
    with Image.new("RGB", (8, 8), color) as image:
        image.save(output, "PNG")
    return output.getvalue()


def create_draft(request_api, **fields):
    response = request_api("POST", "/products", json={
        "name": "Test product", "sku": "T12", "price": "12.00", **fields,
    })
    assert response.status_code == 201
    product = response.json()
    assert product["publication_status"] == "draft"
    return product["id"]


def test_draft_preview_publication_and_cover_order(request_api, anonymous_api, tmp_path):
    product_id = create_draft(request_api)
    path = f"/products/{product_id}"
    images = f"{path}/images"
    publish = {"publication_status": "published"}
    assert request_api("PATCH", f"{path}/publication", json=publish).status_code == 409
    assert request_api("GET", path).json()["publication_status"] == "draft"
    assert anonymous_api("POST", images, content=png()).status_code == 401

    first = request_api("POST", images, content=png()).json()
    second = request_api("POST", images, content=png("red")).json()
    first_url = f"{images}/{first['id']}"
    second_url = f"{images}/{second['id']}"
    assert request_api("GET", images).json() == [first, second]
    assert anonymous_api("GET", first_url).status_code == 401
    assert anonymous_api("GET", f"/shop{first_url}").status_code == 404

    preview = request_api("GET", first_url)
    assert preview.headers["content-type"] == "image/webp"
    with Image.open(BytesIO(preview.content)) as image:
        assert image.format == "WEBP"
    assert request_api("PATCH", f"{path}/publication", json=publish).json()["publication_status"] == "published"
    assert anonymous_api("GET", f"/shop{first_url}").content == preview.content
    assert request_api("DELETE", first_url).status_code == 204
    assert request_api("GET", images).json() == [second]
    assert request_api("DELETE", second_url).status_code == 409
    assert anonymous_api("GET", f"/shop{second_url}").status_code == 200

    assert request_api("PATCH", f"{path}/publication", json={"publication_status": "draft"}).status_code == 200
    assert anonymous_api("GET", f"/shop{second_url}").status_code == 404
    assert request_api("DELETE", second_url).status_code == 204
    assert list((tmp_path / "product-images").iterdir()) == []


def test_invalid_and_oversize_uploads_are_rejected(request_api):
    product_id = create_draft(request_api)
    images = f"/products/{product_id}/images"
    assert request_api("POST", images, content=b'<svg onload="alert(1)"/>').status_code == 422
    assert request_api("POST", images, content=png()[:45]).status_code == 422
    assert request_api("POST", images, content=b"x" * (publication.MAX_IMAGE_BYTES + 1)).status_code == 413
    assert request_api("GET", images).json() == []


def test_seller_can_change_cover_and_filter_listing_states(request_api, anonymous_api):
    product_id = create_draft(request_api)
    path = f"/products/{product_id}"
    image_path = f"{path}/images"
    first = request_api("POST", image_path, content=png()).json()
    second = request_api("POST", image_path, content=png("red")).json()

    def list_for(status):
        return request_api("GET", "/products", params={"listing_status": status}).json()["items"]

    assert list_for("draft")[0]["cover_image_id"] == first["id"]
    assert list_for("unpublished") == []
    assert request_api("PATCH", f"{path}/publication", json={"publication_status": "published"}).status_code == 200
    assert list_for("published")[0]["cover_image_id"] == first["id"]

    cover = f"{image_path}/{second['id']}/cover"
    assert anonymous_api("PATCH", cover).status_code == 401
    assert request_api("PATCH", cover).status_code == 204
    assert request_api("PATCH", cover).status_code == 204
    assert [image["id"] for image in request_api("GET", image_path).json()] == [second["id"], first["id"]]
    assert list_for("published")[0]["cover_image_id"] == second["id"]
    assert anonymous_api("GET", f"/shop{path}").json()["product"]["cover_image_id"] == second["id"]

    unlisted = request_api("PATCH", f"{path}/publication", json={"publication_status": "draft"}).json()
    assert unlisted["listing_status"] == "unpublished"
    assert list_for("unpublished")[0]["id"] == product_id
    assert list_for("published") == [] and list_for("draft") == []
    assert anonymous_api("GET", f"/shop{path}").status_code == 404


def test_sold_out_public_image_and_product_deletion(request_api, anonymous_api, tmp_path):
    product_id = create_draft(request_api, fulfillment_type="in_stock", stock=0)
    path = f"/products/{product_id}"
    image = request_api("POST", f"{path}/images", content=png()).json()
    public_image = f"/shop{path}/images/{image['id']}"
    assert request_api("PATCH", f"{path}/publication", json={"publication_status": "published"}).status_code == 200
    assert anonymous_api("GET", public_image).status_code == 404
    assert request_api("PATCH", path, json={"stock": 1}).status_code == 200
    assert anonymous_api("GET", public_image).status_code == 200
    assert request_api("DELETE", path).status_code == 204
    assert anonymous_api("GET", public_image).status_code == 404
    assert list((tmp_path / "product-images").iterdir()) == []


def test_failed_upload_commit_removes_new_file(api_database, tmp_path, monkeypatch):
    with Session(api_database) as session, session.begin():
        session.add(Product(id=1, sku="T12", name="Test product", price_cents=100, stock=0))
    directory = tmp_path / "files"
    with Session(api_database) as session:
        image = publication.upload_image(session, directory, 1, png())
        expected = publication.image_path(directory, 1, image.id)

        def fail_commit():
            session.flush()
            raise RuntimeError("simulated database error")

        monkeypatch.setattr(session, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="simulated database error"):
            publication.upload_image(session, directory, 1, png("red"))
        assert list(directory.iterdir()) == [expected]
        assert len(publication.list_images(session, 1)) == 1


def test_publish_and_last_image_removal_cannot_both_succeed(api_database, tmp_path):
    with Session(api_database) as session, session.begin():
        session.add(Product(id=1, sku="T12", name="Test product", price_cents=100, stock=0))
    with Session(api_database, expire_on_commit=False) as session:
        image_id = publication.upload_image(session, tmp_path, 1, png()).id
    ready = Barrier(2, timeout=5)

    def run(operation):
        with Session(api_database) as session:
            ready.wait()
            try:
                operation(session)
            except ConflictError:
                return False
            return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        publish = pool.submit(run, lambda session: publication.set_publication(
            session, tmp_path, 1, PublicationStatus.PUBLISHED,
        ))
        delete = pool.submit(run, lambda session: publication.delete_image(session, tmp_path, 1, image_id))
        published, removed = publish.result(), delete.result()
    assert published != removed
    with Session(api_database) as session:
        assert (session.get(Product, 1).publication_status == "published") == published
        assert bool(publication.list_images(session, 1)) == published
