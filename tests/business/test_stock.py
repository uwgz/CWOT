from tests.conftest import general
import re
from datetime import date

from app.extensions import db
from app.models import Product, Role, StockMovement, Transaction
from app.routes.business.stock.services import generate_sku


def purchase(**overrides):
    data = {"mode": "new", "product_type": general(), "product_id": "", "name": "Rice 50kg", "quantity": "100", "unit_cost": "38000",
            "purchased_on": date.today().isoformat(), "notes": "Paid cash"}
    data.update(overrides)
    return data


def test_new_product_gets_sku_defaults_and_expense(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.post("/kigaliretail/stock/buy", data=purchase(notes="Supplier: Agro Inputs, paid MoMo")).status_code == 302
    product = Product.query.one()
    assert re.fullmatch(r"RICE\d{4}", product.sku)
    assert product.quantity == 100 and product.min_level == 25 and product.selling_price == 47500  # 25% / +25%
    movement = StockMovement.query.one()
    assert movement.kind == "purchase" and movement.total_cost == 3_800_000 and "Agro Inputs" in movement.note
    bought = Transaction.query.one()   # always recorded, no tick box — as stock, not as an expense
    assert bought.kind == "stock" and bought.amount == 3_800_000 and bought.category == "Stock purchases"


def test_refill_keeps_price_and_minimum(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())
    product = Product.query.one()
    client.post("/kigaliretail/stock/buy", data=purchase(mode="refill", product_id=str(product.id), name="", quantity="25", unit_cost="39000"))
    db.session.refresh(product)
    assert product.quantity == 125 and product.unit_cost == 39000
    assert product.min_level == 25 and product.selling_price == 47500
    assert Transaction.query.count() == 2


def test_refill_needs_a_product(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/stock/buy", data=purchase(mode="refill", name=""))
    assert res.status_code == 422 and b"Search and pick a product" in res.data


def test_duplicate_product_name_rejected(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())
    res = client.post("/kigaliretail/stock/buy", data=purchase(name="rice 50KG"))
    assert res.status_code == 422 and b"already exists" in res.data
    assert Product.query.count() == 1


def test_validation_errors(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/stock/buy", data=purchase(name="", quantity="0", unit_cost=""))
    assert res.status_code == 422
    assert b"Enter a product name" in res.data and b"Enter a quantity" in res.data and b"Enter the cost" in res.data


def test_set_price_and_minimum(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())
    product = Product.query.one()
    assert client.post(f"/kigaliretail/stock/{product.ref}/price", data={"selling_price": "50000"}).status_code == 302
    assert client.post(f"/kigaliretail/stock/{product.ref}/minimum", data={"min_level": "40"}).status_code == 302
    db.session.refresh(product)
    assert product.selling_price == 50000 and product.min_level == 40
    assert client.post(f"/kigaliretail/stock/{product.ref}/price", data={"selling_price": "-1"}).status_code == 422


def test_sku_format_and_uniqueness(app, make_user):
    user = make_user()
    for i in range(30):
        db.session.add(Product(business_id=user.business_id, sku=generate_sku(user.business_id, "Oil"), name=f"Oil {i}"))
        db.session.flush()
    skus = [p.sku for p in Product.query.all()]
    assert len(set(skus)) == 30 and all(re.fullmatch(r"OILX\d{4}", s) for s in skus)


def test_staff_can_view_but_not_buy(client, make_user, sign_in):
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    sign_in(username="kevin.n")
    page = client.get("/kigaliretail/stock/")
    assert page.status_code == 200 and b"buyModal" not in page.data
    assert client.post("/kigaliretail/stock/buy", data=purchase()).status_code == 403


def test_cannot_touch_another_businesss_product(client, make_user, sign_in):
    other = make_user(business="Kigali Agro", username="eric.n", name="Eric N")
    db.session.add(Product(business_id=other.business_id, sku="SEED0001", name="Seeds", quantity=5, selling_price=100))
    db.session.commit()
    seeds = Product.query.filter_by(name="Seeds").one()
    make_user()
    sign_in()
    res = client.post("/kigaliretail/stock/buy", data=purchase(mode="refill", product_id=str(seeds.id), name=""))
    assert res.status_code == 422
    assert client.post(f"/kigaliretail/stock/{seeds.ref}/price", data={"selling_price": "1"}).status_code == 404
    db.session.refresh(seeds)
    assert seeds.quantity == 5 and seeds.selling_price == 100


def test_notes_are_required(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/stock/buy", data=purchase(notes=""))
    assert res.status_code == 422 and b"Add a note" in res.data
    assert Product.query.count() == 0


def test_product_photos_up_to_four_admins_add_and_remove(app, client, make_user, sign_in):
    from io import BytesIO

    from PIL import Image

    from app.models import ProductPhoto, Role

    make_user()
    make_user(username="eric.s", role=Role.STAFF, name="Eric S")
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())
    product = Product.query.one()
    url = f"/kigaliretail/stock/products/{product.id}/photos"

    def jpg():
        out = BytesIO()
        Image.new("RGB", (2400, 1800), "teal").save(out, "JPEG")
        out.seek(0)
        return out

    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert "photosModal" in page and f'data-product-photos="{product.id}"' in page
    for i in range(4):
        res = client.post(url, data={"photo": (jpg(), "p.jpg")}, content_type="multipart/form-data")
        assert res.status_code == 200 and len(res.get_json()["photos"]) == i + 1
    res = client.post(url, data={"photo": (jpg(), "p.jpg")}, content_type="multipart/form-data")
    assert res.status_code == 422 and "at most 4" in res.get_json()["error"]           # four at most
    first = res.get_json()["photos"][0]
    img = client.get(first["url"])
    assert img.status_code == 200 and Image.open(BytesIO(img.data)).size == (1200, 900)   # small, all 4:3
    assert client.post(first["url"].replace(".jpg", "/delete")).get_json()["ok"]
    assert ProductPhoto.query.count() == 3
    assert url in client.get("/kigaliretail/stock/").get_data(as_text=True)              # still on the page

    client.post("/firm/logout")
    sign_in(username="eric.s")                                                           # staff look, don't change
    assert client.get(first["url"].replace(first["url"].split("/")[-1], ProductPhoto.query.first().code + ".jpg")).status_code == 200
    assert client.post(url, data={"photo": (jpg(), "p.jpg")}, content_type="multipart/form-data").status_code == 403


def test_managers_add_and_remove_product_photos_too(client, make_user, sign_in):
    from io import BytesIO

    from PIL import Image

    from app.models import ProductPhoto

    make_user()
    make_user(username="mary.m", role=Role.MANAGER, name="Mary M")
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())
    product = Product.query.one()
    client.post("/firm/logout")
    sign_in(username="mary.m")
    out = BytesIO()
    Image.new("RGB", (800, 600), "orange").save(out, "JPEG")
    out.seek(0)
    url = f"/kigaliretail/stock/products/{product.id}/photos"
    res = client.post(url, data={"photo": (out, "p.jpg")}, content_type="multipart/form-data")
    assert res.status_code == 200 and len(res.get_json()["photos"]) == 1
    assert 'data-can-edit="1"' in client.get("/kigaliretail/stock/").get_data(as_text=True)
    first = res.get_json()["photos"][0]
    assert client.post(first["url"].replace(".jpg", "/delete")).get_json()["ok"]
    assert ProductPhoto.query.count() == 0


B = "/kigaliretail"
BUY = B + "/stock/buy"


def test_rename_item_gives_a_type_and_two_products_may_share_a_name(client, make_user, sign_in):
    from app.models import Product

    make_user()
    sign_in()
    client.post(BUY, data=purchase(name="Cement", quantity="10", unit_cost="9000"))
    client.post(BUY, data=purchase(name="Cement 2", quantity="5", unit_cost="9500", checked_similar="1"))   # "I checked"
    one, two = Product.query.filter_by(name="Cement").one(), Product.query.filter_by(name="Cement 2").one()
    assert client.post(f"{B}/stock/{one.ref}/rename", data={"name": "Cement", "variant": "Type 1"}).status_code == 302
    assert one.variant == "Type 1" and one.name == "Cement Type 1" and one.base_name == "Cement"   # part of the name
    # the same name with another type: allowed; the same name and type: refused
    res = client.post(f"{B}/stock/{two.ref}/rename", data={"name": "Cement", "variant": "type 1"}, follow_redirects=True)
    assert b"Choose another name or type" in res.data and two.name == "Cement 2"
    client.post(f"{B}/stock/{two.ref}/rename", data={"name": "Cement", "variant": "Type 2"})
    assert (two.name, two.variant) == ("Cement Type 2", "Type 2") and two.sku != one.sku
    page = client.get(B + "/stock/").get_data(as_text=True)
    assert '<b>Cement</b> <b class="text-brand">Type 1</b>' in page and '<b class="text-brand">Type 2</b>' in page
    # an empty type takes it away
    client.post(f"{B}/stock/{one.ref}/rename", data={"name": "Cement", "variant": ""})
    assert one.variant is None and one.name == "Cement"
    # everywhere else the product shows, the type comes with its name (an order, a report …)
    client.post(f"{B}/stock/{two.ref}/rename", data={"name": "Cement", "variant": "Type 2"})
    from tests.business.test_returns import sell
    sell(client, two, qty=1, price=12000)
    assert "Cement Type 2" in client.get(B + "/sales/").get_data(as_text=True)


def test_code_photos_and_rename_are_on_the_product_not_on_a_purchase(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(BUY, data=purchase(name="Cement", quantity="10", unit_cost="9000"))
    page = client.get(B + "/stock/").get_data(as_text=True)
    current, purchases = page.split('id="purchases"', 1) if 'id="purchases"' in page else page.split(">Purchases<", 1)
    for modal in ("codesModal", "photosModal", "renameModal"):
        assert f'data-open-modal="{modal}"' in current.split("Your current stock", 1)[1], modal
        assert f'data-open-modal="{modal}"' not in purchases.split("</table>", 1)[0], modal
