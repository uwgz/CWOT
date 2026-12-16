import re
from datetime import date

from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import Product, Role, Sale, StockMovement, Transaction


def add_product(user, name="Rice 50kg", qty=50, price=46000, cost=38000, min_level=10, sku=None):
    p = Product(business_id=user.business_id, sku=sku or (Product.sku_prefix(name) + str(1000 + qty)[-4:]), name=name,
                quantity=qty, min_level=min_level, unit_cost=cost, selling_price=price, stock_cost=qty * cost)
    db.session.add(p)
    db.session.commit()
    return p


def sale_data(lines, **overrides):
    data = MultiDict({"sold_on": date.today().isoformat(), "notes": "Paid by MoMo"})
    for key, value in overrides.items():
        data[key] = value
    for product_id, qty, price in lines:
        data.add("item_product", str(product_id))
        data.add("item_qty", str(qty))
        data.add("item_price", str(price))
    return data


def test_sale_reduces_stock_and_records_income(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    oil = add_product(user, name="Cooking oil 20L", qty=10, price=51000)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 3, 46000), (oil.id, 2, 50000)]))
    assert res.status_code == 302
    sale = Sale.query.one()
    assert sale.invoice_no == "S-INV-01" and sale.number == 1 and sale.total == 3 * 46000 + 2 * 50000 and sale.notes == "Paid by MoMo"
    db.session.refresh(rice)
    db.session.refresh(oil)
    assert rice.quantity == 47 and oil.quantity == 8
    assert StockMovement.query.filter_by(kind="sale").count() == 2
    income = Transaction.query.one()
    assert income.kind == "income" and income.amount == sale.total and income.source == "sale"


def test_notes_are_required(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)], notes=""))
    assert res.status_code == 422 and b"Add a note" in res.data
    assert Sale.query.count() == 0


def test_cannot_sell_more_than_in_stock_and_nothing_changes(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=5)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 6, 46000)]))
    assert res.status_code == 422 and b"Only 5 of Rice 50kg left" in res.data
    db.session.refresh(rice)
    assert rice.quantity == 5 and Sale.query.count() == 0 and Transaction.query.count() == 0


def test_sale_needs_items_and_customer(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([]))
    assert res.status_code == 422 and b"Add at least one item" in res.data


def test_numbers_are_per_business(client, make_user, sign_in):
    agro_user = make_user(business="Kigali Agro", username="eric.n", name="Eric N")
    seeds = add_product(agro_user, name="Seeds")
    retail_user = make_user()
    rice = add_product(retail_user)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    client.post("/firm/logout")
    sign_in(business="Kigali Agro", username="eric.n")
    client.post("/kigaliagro/sales/new", data=sale_data([(seeds.id, 1, 1000)]))
    numbers = sorted((s.business_id, s.number) for s in Sale.query.all())
    assert numbers == sorted([(retail_user.business_id, 1), (retail_user.business_id, 2), (agro_user.business_id, 1)])


def test_cannot_sell_another_businesss_product(client, make_user, sign_in):
    other = make_user(business="Kigali Agro", username="eric.n", name="Eric N")
    seeds = add_product(other, name="Seeds", qty=5)
    make_user()
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(seeds.id, 1, 1000)]))
    assert res.status_code == 422 and b"no longer exists" in res.data
    db.session.refresh(seeds)
    assert seeds.quantity == 5


def test_search(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    sign_in()
    from tests.business.test_pending_sales import order, partner

    order(client, rice, partner(user, "Huye Traders"), price=46000, qty=1)
    order(client, rice, partner(user, "Rubavu Hotel"), price=46000, qty=1)
    page = client.get("/kigaliretail/sales/?q=huye").data
    listed = page[page.index(b"<table"):page.index(b"</table>")]       # the list (Waiting for payment shows both)
    assert b"S-INV-01" in listed and b"S-INV-02" not in listed                 # Huye's order, not Rubavu's


def test_staff_can_sell_view_only_cannot(client, make_user, sign_in):
    user = make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    rice = add_product(user)
    make_user(username="vera.v", role=Role.VIEW_ONLY, name="Vera V")
    sign_in(username="kevin.n")
    assert client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)])).status_code == 302
    client.post("/firm/logout")
    sign_in(username="vera.v")
    assert client.get("/kigaliretail/sales/").status_code == 403
    assert client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)])).status_code == 403


def test_low_stock_warning_after_sale(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=12, min_level=10)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 5, 46000)]), follow_redirects=True)
    assert b"now below its minimum" in res.data


def test_same_product_twice_is_refused(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000), (rice.id, 2, 46000)]))
    assert res.status_code == 422 and b"same product is on two rows" in res.data
    assert Sale.query.count() == 0


def test_sales_below_or_above_the_price_are_shown_to_administrators_only(client, make_user, sign_in):
    from app.models import Notification

    boss = make_user()
    make_user(username="eric.s", role=Role.STAFF, name="Eric S")
    rice = add_product(boss)                                                     # selling price 46,000
    sign_in(username="eric.s")
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 40000)]))   # below
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 50000)]))   # above
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))   # at the price
    under, over, fair = Sale.query.order_by(Sale.number).all()
    assert under.price_check == ("under", -6000) and over.price_check == ("over", 4000) and fair.price_check == (None, 0)
    assert under.items[0].list_price == 46000
    staff_page = client.get("/kigaliretail/sales/").get_data(as_text=True)
    assert "Underpriced" not in staff_page and "below the selling prices" not in staff_page      # staff see nothing
    assert "Underpriced" not in client.get("/kigaliretail/sales/?price=under").get_data(as_text=True)   # ignored

    notes = Notification.query.filter_by(kind="price", user_id=boss.id).all()
    assert len(notes) == 2 and {n.title for n in notes} == {f"Sold below the price: {under.invoice_no}",
                                                             f"Sold above the price: {over.invoice_no}"}
    client.post("/firm/logout")
    sign_in()
    page = client.get("/kigaliretail/sales/").get_data(as_text=True)
    assert "Underpriced" in page and "6,000 RWF below the selling prices" in page
    def table(html):                                                             # just the sales table
        return html.split("<tbody>", 1)[1].split("</tbody>", 1)[0] if "<tbody>" in html else ""

    only_under = table(client.get("/kigaliretail/sales/?price=under").get_data(as_text=True))
    assert under.invoice_no in only_under and over.invoice_no not in only_under and fair.invoice_no not in only_under
    only_over = table(client.get("/kigaliretail/sales/?price=over").get_data(as_text=True))
    assert over.invoice_no in only_over and under.invoice_no not in only_over
