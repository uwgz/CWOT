"""Stock locations: bought stock arrives in Bulk H/W, sales take from the fewest first, moves and refills."""
from app.extensions import db
from app.models import Location, Notification, Product, ProductLocation, Role, Sale, StockMovement, StockTransfer
from app.models.business.stock import BULK_LOCATION
from tests.business.test_sales import add_product, sale_data
from tests.business.test_stock import purchase


def place(product, **where):
    """Put a product in named locations: place(oil, A=10, B=35, C=400). Its total becomes the sum."""
    for name, qty in where.items():
        loc = Location.query.filter_by(business_id=product.business_id, name=name).first()
        if loc is None:
            loc = Location(business_id=product.business_id, name=name)
            db.session.add(loc)
            db.session.flush()
        db.session.add(ProductLocation(business_id=product.business_id, product_id=product.id, location_id=loc.id,
                                       quantity=qty))
    product.quantity = sum(where.values())
    db.session.commit()
    return product


def where(product):
    db.session.refresh(product)
    return {pl.location.name: pl.quantity for pl in product.places if pl.quantity}


def loc_id(business_id, name):
    return Location.query.filter_by(business_id=business_id, name=name).one().id


def test_bought_stock_arrives_in_the_hallway_and_managers_are_told(client, make_user, sign_in):
    boss = make_user()
    manager = make_user(username="kevin.m", role=Role.MANAGER)
    sign_in()
    res = client.post("/kigaliretail/stock/buy", data=purchase(name="Coconut oil 1L", quantity="100"), follow_redirects=True)
    assert BULK_LOCATION.encode() in res.data and b"Press Move" in res.data
    oil = Product.query.one()
    assert where(oil) == {BULK_LOCATION: 100}
    assert StockMovement.query.one().location.name == BULK_LOCATION
    for person in (boss, manager):
        note = Notification.query.filter_by(user_id=person.id, kind="stock").one()
        assert note.title == "Move 100 Coconut oil 1L to its place"


def test_a_sale_takes_from_the_location_with_the_fewest_first(client, make_user, sign_in):
    """The example: 10 in A, 35 in B, 400 in C; selling 100 takes 10 from A, 35 from B and 55 from C."""
    user = make_user()
    oil = place(add_product(user, name="Coconut oil 1L", qty=0, price=5000), C=400, A=10, B=35)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(oil.id, 100, 5000)]), follow_redirects=True)
    assert b"Take Coconut oil 1L from: A 10, B 35, C 55." in res.data
    assert where(oil) == {"C": 345} and oil.quantity == 345
    taken = {m.location.name: -m.quantity for m in StockMovement.query.filter_by(kind="sale")}
    assert taken == {"A": 10, "B": 35, "C": 55}


def test_deleting_a_sale_puts_items_back_where_they_were(client, make_user, sign_in):
    user = make_user()
    oil = place(add_product(user, name="Coconut oil 1L", qty=0), A=10, B=35, C=400)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(oil.id, 100, 5000)]))
    sale = Sale.query.one()
    assert client.post(f"/kigaliretail/sales/{sale.ref}/delete").status_code == 302
    assert where(oil) == {"A": 10, "B": 35, "C": 400} and oil.quantity == 445


def test_move_and_refill(client, make_user, sign_in):
    user = make_user()
    oil = place(add_product(user, name="Coconut oil 1L", qty=0), **{BULK_LOCATION: 100, "A": 5})
    sign_in()
    bid = user.business_id
    data = {"move-product_id": oil.id, "move-from_location": loc_id(bid, BULK_LOCATION),
            "move-to_location": loc_id(bid, "A"), "move-quantity": 60}
    res = client.post("/kigaliretail/stock/move", data=data, follow_redirects=True)
    assert b"Refilled A: 60 Coconut oil 1L" in res.data                 # A already had some: a refill
    assert where(oil) == {BULK_LOCATION: 40, "A": 65} and oil.quantity == 105   # the total doesn't change
    data.update({"move-to_location": "new", "move-new_location": "Shelf B", "move-quantity": 40})
    res = client.post("/kigaliretail/stock/move", data=data, follow_redirects=True)
    assert b"Moved Shelf B: 40" in res.data
    assert where(oil) == {"A": 65, "Shelf B": 40}
    assert [t.refill for t in StockTransfer.query.order_by(StockTransfer.id)] == [True, False]


def test_cannot_move_more_than_is_there(client, make_user, sign_in):
    user = make_user()
    oil = place(add_product(user, name="Coconut oil 1L", qty=0), A=5, B=1)
    sign_in()
    bid = user.business_id
    res = client.post("/kigaliretail/stock/move", data={"move-product_id": oil.id, "move-from_location": loc_id(bid, "A"),
                                            "move-to_location": loc_id(bid, "B"), "move-quantity": 6})
    assert res.status_code == 422 and b"A only has 5" in res.data
    res = client.post("/kigaliretail/stock/move", data={"move-product_id": oil.id, "move-from_location": loc_id(bid, "A"),
                                            "move-to_location": loc_id(bid, "A"), "move-quantity": 1})
    assert res.status_code == 422 and b"two different locations" in res.data
    assert where(oil) == {"A": 5, "B": 1}


def test_stock_from_before_locations_goes_to_the_hallway(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=50)                    # no locations yet
    sign_in()
    assert client.get("/kigaliretail/stock/").status_code == 200
    assert where(rice) == {BULK_LOCATION: 50}


def test_correcting_a_purchase_takes_from_the_hallway_first(client, make_user, sign_in):
    make_user(role=Role.ADMIN)
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(name="Coconut oil 1L", quantity="100"))
    oil = Product.query.one()
    bid = oil.business_id
    client.post("/kigaliretail/stock/locations", data={"loc-name": "A"})
    client.post("/kigaliretail/stock/move", data={"move-product_id": oil.id, "move-from_location": loc_id(bid, BULK_LOCATION),
                                      "move-to_location": loc_id(bid, "A"), "move-quantity": 70})
    movement = StockMovement.query.filter_by(kind="purchase").one()
    res = client.post(f"/kigaliretail/stock/purchases/{movement.id}/edit",
                      data={"purchase-quantity": 80, "purchase-unit_cost": 38000,
                            "purchase-occurred_on": movement.occurred_on.isoformat(), "purchase-note": "Paid cash"})
    assert res.status_code == 302
    assert where(oil) == {BULK_LOCATION: 10, "A": 70} and oil.quantity == 80


def test_managing_locations(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.get("/kigaliretail/stock/")                                                    # Bulk H/W exists from the start
    bid = user.business_id
    assert client.post("/kigaliretail/stock/locations", data={"loc-name": "Shelf A"}).status_code == 302
    res = client.post("/kigaliretail/stock/locations", data={"loc-name": "shelf a"})
    assert res.status_code == 422 and b"already a location called" in res.data
    client.post("/kigaliretail/stock/locations", data={"loc-location_id": loc_id(bid, "Shelf A"), "loc-name": "Front shelf"})
    assert Location.query.filter_by(business_id=bid, name="Front shelf").count() == 1
    rice = place(add_product(user, qty=0), **{"Front shelf": 3})
    res = client.post("/kigaliretail/stock/locations/delete", data={"location_id": loc_id(bid, "Front shelf")}, follow_redirects=True)
    assert b"still holds stock" in res.data
    res = client.post("/kigaliretail/stock/locations/delete", data={"location_id": loc_id(bid, BULK_LOCATION)}, follow_redirects=True)
    assert b"where bought stock arrives, so it can" in res.data and Location.query.filter_by(is_bulk=True).count() == 1
    assert where(rice) == {"Front shelf": 3}


def test_staff_can_move_but_not_manage_locations(client, make_user, sign_in):
    boss = make_user()
    make_user(username="eric.s", role=Role.STAFF)
    oil = place(add_product(boss, name="Coconut oil 1L", qty=0), A=5, B=0)
    sign_in(username="eric.s")
    bid = boss.business_id
    res = client.post("/kigaliretail/stock/move", data={"move-product_id": oil.id, "move-from_location": loc_id(bid, "A"),
                                            "move-to_location": loc_id(bid, "B"), "move-quantity": 2})
    assert res.status_code == 302 and where(oil) == {"A": 3, "B": 2}
    assert client.post("/kigaliretail/stock/locations", data={"loc-name": "Shelf Z"}).status_code == 403


def test_locations_belong_to_one_business(client, make_user, sign_in):
    retail = make_user()
    agro = make_user(business="Kigali Agro")
    other = place(add_product(agro, name="Seeds", qty=0), Barn=5)
    mine = place(add_product(retail, name="Rice", qty=0), A=5)
    sign_in()
    res = client.post("/kigaliretail/stock/move", data={"move-product_id": mine.id, "move-from_location": loc_id(retail.business_id, "A"),
                                            "move-to_location": loc_id(agro.business_id, "Barn"), "move-quantity": 1})
    assert res.status_code == 404
    assert where(mine) == {"A": 5} and where(other) == {"Barn": 5}


def test_a_product_with_nothing_left_can_be_deleted(client, make_user, sign_in):
    """Bought, moved and sold by mistake, then every record deleted: the product itself can go too."""
    make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(name="SimeRwa", quantity="40"))
    oil = Product.query.one()
    bid = oil.business_id
    client.post("/kigaliretail/stock/locations", data={"loc-name": "SA-L1"})
    client.post("/kigaliretail/stock/move", data={"move-product_id": oil.id, "move-from_location": loc_id(bid, BULK_LOCATION),
                                                  "move-to_location": loc_id(bid, "SA-L1"), "move-quantity": 40})
    client.post("/kigaliretail/sales/new", data=sale_data([(oil.id, 20, 31250)]))

    # with a sale and a purchase it stays (and the purchase can't go while its items are sold)
    assert b"still has purchases or sales" in client.post(f"/kigaliretail/stock/{oil.sku}/delete", follow_redirects=True).data
    movement = StockMovement.query.filter_by(kind="purchase").one()
    assert b"the rest were sold" in client.post(f"/kigaliretail/stock/purchases/{movement.id}/delete", follow_redirects=True).data

    # delete the sale, then the purchase: nothing is left but the product row
    client.post(f"/kigaliretail/sales/{Sale.query.one().ref}/delete")
    res = client.post(f"/kigaliretail/stock/purchases/{movement.id}/delete", follow_redirects=True)
    assert b"remove the product" in res.data and db.session.get(Product, oil.id).quantity == 0
    assert StockTransfer.query.count() == 1                                   # the move is still in Recent moves
    assert b"Delete SimeRwa" in client.get("/kigaliretail/stock/").data       # its delete button shows

    res = client.post(f"/kigaliretail/stock/{oil.sku}/delete", follow_redirects=True)
    assert b"SimeRwa was removed from your stock list" in res.data           # the message (shown once)
    assert db.session.get(Product, oil.id) is None
    assert StockTransfer.query.count() == 0 and ProductLocation.query.count() == 0
    assert b"SimeRwa" not in client.get("/kigaliretail/stock/").data          # and nowhere on the page after it


def test_only_administrators_delete_products(client, make_user, sign_in):
    boss = make_user()
    make_user(username="aline.m", role=Role.MANAGER, name="Aline M")
    empty = add_product(boss, name="Unused", qty=0)
    sign_in(username="aline.m")
    assert client.post(f"/kigaliretail/stock/{empty.sku}/delete").status_code == 403
    assert db.session.get(Product, empty.id) is not None


def test_location_labels_print_every_name_in_capitals(client, make_user, sign_in):
    from app.routes.business.stock import labels

    from tests.business.test_stock import purchase

    user = make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())                   # the Locations card shows with products
    for name in ("Shelf a", "Back store"):
        client.post("/kigaliretail/stock/locations", data={"loc-location_id": "", "loc-name": name})
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert "Print labels" in page and "labelsModal" in page
    res = client.get("/kigaliretail/stock/locations/labels.pdf?w=60&h=12&paper=A4&margin=10&gap=2&cut=1&barcode=1")
    assert res.status_code == 200 and res.data[:4] == b"%PDF" and res.mimetype == "application/pdf"
    assert labels.grid(labels.clean({"w": "60", "h": "12", "margin": "10", "gap": "2", "paper": "A4"})) == (3, 19)
    too_big = client.get("/kigaliretail/stock/locations/labels.pdf?w=200&h=100&margin=30")
    assert too_big.status_code == 302                                          # back, with what to change
    assert Location.query.filter_by(business_id=user.business_id).count() >= 2


def test_delete_empty_locations_in_one_go(client, make_user, sign_in):
    """Locations ▸ ≡ ▸ Delete empty locations (managers): the ones holding stock and Bulk H/W stay."""
    from app.models import Location
    from tests.business.test_sales import add_product

    user = make_user()
    make_user(username="eric.n", role="staff", name="Eric N")
    sign_in()
    for name in ("SH:A-01-01", "SH:A-01-02", "SH:A-01-03"):
        client.post("/kigaliretail/stock/locations", data={"loc-name": name})
    place(add_product(user, "Cement 50kg", qty=4, sku="CEME1004"), **{"SH:A-01-01": 4})
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert "Delete empty locations" in page and "Delete 2 empty locations?" in page
    client.post("/firm/logout")
    sign_in(username="eric.n")
    assert client.post("/kigaliretail/stock/locations/delete-empty").status_code in (302, 403)
    assert Location.query.filter_by(business_id=user.business_id).count() == 4
    client.post("/firm/logout")
    sign_in()
    page = client.post("/kigaliretail/stock/locations/delete-empty", follow_redirects=True).get_data(as_text=True)
    assert "2 empty locations deleted." in page and "Delete empty locations" not in page
    assert sorted(n for (n,) in Location.query.filter_by(business_id=user.business_id).with_entities(Location.name)) == \
        ["Bulk H/W", "SH:A-01-01"]


def test_a_made_product_can_be_moved_out_of_bulk(client, make_user, sign_in):
    """A product made in Manufacture waits in Bulk H/W: its Move pop-up knows it (Buy still doesn't offer it)."""
    import json
    import re

    from app.extensions import db
    from tests.business.test_sales import add_product

    user = make_user()
    sign_in()
    made = add_product(user, "Bread loaf", qty=12, sku="BREA1001")
    made.made = True
    db.session.commit()
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert f'data-move-product="{made.id}"' in page
    move = json.loads(re.search(r"const products = (\[.*?\]);\n", page).group(1))
    assert any(p["id"] == made.id and p["made"] for p in move)
