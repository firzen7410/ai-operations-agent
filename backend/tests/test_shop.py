from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy.orm import Session

from backend.app.models import FulfillmentType, Product, ProductCategory, PublicationStatus
from backend.app.services import product_publication as publication


@pytest.fixture
def catalog(api_database, tmp_path):
    buffer = BytesIO()
    with Image.new("RGB", (4, 4), "blue") as image:
        image.save(buffer, "PNG")
    data = buffer.getvalue()
    directory = tmp_path / "product-images"

    with Session(api_database, expire_on_commit=False) as session:
        kitchen, home, hidden = (ProductCategory(name=name) for name in ("Kitchen", "Home", "Hidden"))
        session.add_all([kitchen, home, hidden])
        session.flush()
        products = {
            "procurement": Product(
                name="Filter", sku="SKU-FILTER", price_cents=1295, stock=0, category_id=kitchen.id,
            ),
            "another": Product(
                name="Container", sku="SKU-CONTAINER", price_cents=550, stock=40, category_id=home.id,
            ),
            "in_stock": Product(
                name="Scale", sku="SKU-SCALE", price_cents=2345, stock=3,
                category_id=kitchen.id, fulfillment_type=FulfillmentType.IN_STOCK,
            ),
            "sold_out": Product(
                name="Kettle", sku="SKU-KETTLE", price_cents=2125, stock=0,
                category_id=hidden.id, fulfillment_type=FulfillmentType.IN_STOCK,
            ),
            "draft": Product(
                name="Mug", sku="SKU-MUG", price_cents=988, stock=6, category_id=hidden.id,
            ),
        }
        session.add_all(products.values())
        session.commit()
        product_ids = {name: product.id for name, product in products.items()}
        image_ids = {}
        for name, product_id in product_ids.items():
            image_ids[name] = [str(publication.upload_image(session, directory, product_id, data).id)]
            if name == "procurement":
                image_ids[name].append(str(publication.upload_image(session, directory, product_id, data).id))
            if name != "draft":
                publication.set_publication(session, directory, product_id, PublicationStatus.PUBLISHED)

        return product_ids, image_ids, kitchen.id, home.id


def test_public_catalog_filters_and_paginates_visible_products(catalog, anonymous_api):
    ids, images, kitchen, home = catalog
    endpoint = "/shop/products"
    result = anonymous_api("GET", endpoint)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert result.json()["total"] == 2
    assert result.json()["items"][0] == {
        "id": ids["procurement"], "name": "Filter", "price": "12.95",
        "category": {"id": kitchen, "name": "Kitchen"},
        "cover_image_id": images["procurement"][0], "fulfillment_type": "procurement",
    }
    assert "stock" not in result.json()["items"][1]

    page = anonymous_api("GET", endpoint, params={"limit": 1, "offset": 1}).json()
    assert [product["id"] for product in page["items"]] == [ids["another"]]
    assert (page["total"], page["limit"], page["offset"]) == (2, 1, 1)

    in_stock = anonymous_api("GET", endpoint, params={"fulfillment_type": "in_stock"}).json()["items"]
    assert [(product["id"], product["stock"]) for product in in_stock] == [(ids["in_stock"], 3)]
    all_items = anonymous_api("GET", endpoint, params={"fulfillment_type": "all"}).json()
    assert all_items["total"] == 3
    assert [product["id"] for product in all_items["items"]] == [
        ids["procurement"], ids["another"], ids["in_stock"],
    ]
    kitchen_items = anonymous_api("GET", endpoint, params={
        "fulfillment_type": "all", "category_id": kitchen, "limit": 1, "offset": 1,
    }).json()
    assert kitchen_items["total"] == 2
    assert [product["id"] for product in kitchen_items["items"]] == [ids["in_stock"]]
    matching = anonymous_api("GET", endpoint, params={"category_id": home}).json()
    assert [product["id"] for product in matching["items"]] == [ids["another"]]
    assert anonymous_api("GET", "/shop/categories").json() == [
        {"id": home, "name": "Home"}, {"id": kitchen, "name": "Kitchen"},
    ]
    assert anonymous_api("GET", endpoint, params={"fulfillment_type": "invalid"}).status_code == 422
    assert anonymous_api("GET", endpoint, params={"category_id": 0}).status_code == 422
    assert anonymous_api("GET", endpoint, params={"limit": 101}).status_code == 422


def test_public_detail_and_images_share_visibility_rules(catalog, request_api, anonymous_api):
    ids, images, _, _ = catalog
    for kind in ("draft", "sold_out"):
        endpoint = f"/shop/products/{ids[kind]}"
        assert anonymous_api("GET", endpoint).status_code == 404
        assert anonymous_api("GET", f"{endpoint}/images/{images[kind][0]}").status_code == 404

    endpoint = f"/shop/products/{ids['procurement']}"
    detail = anonymous_api("GET", endpoint).json()
    assert detail["image_ids"] == images["procurement"]
    assert detail["product"]["cover_image_id"] == images["procurement"][0]
    assert "stock" not in detail["product"]
    assert detail["can_order"] is False
    assert request_api("PATCH", f"/products/{ids['procurement']}", json={"accepts_orders": True}).status_code == 200
    assert anonymous_api("GET", endpoint).json()["can_order"] is True
    assert anonymous_api("GET", f"{endpoint}/images/{images['procurement'][0]}").status_code == 200
    assert request_api("PATCH", f"/products/{ids['procurement']}/publication", json={
        "publication_status": "draft",
    }).status_code == 200
    assert anonymous_api("GET", endpoint).status_code == 404

    endpoint = f"/shop/products/{ids['in_stock']}"
    assert request_api("PATCH", f"/products/{ids['in_stock']}", json={"accepts_orders": True}).status_code == 200
    detail = anonymous_api("GET", endpoint).json()
    assert detail["product"]["stock"] == 3 and detail["can_order"] is False
    assert request_api("PATCH", f"/products/{ids['in_stock']}", json={"stock": 0}).status_code == 200
    assert anonymous_api("GET", endpoint).status_code == 404
    assert anonymous_api("GET", f"{endpoint}/images/{images['in_stock'][0]}").status_code == 404
