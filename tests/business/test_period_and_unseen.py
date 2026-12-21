"""Orders and Stock: the date range (Today … All time) and the administrators' Unseen filter; Today on the
Dashboard and Finance too."""
from tests.conftest import general
from datetime import date, timedelta

from app.extensions import db
from app.models import Sale, SeenMark, StockMovement


def _buy(client, name, qty="10", cost="1000"):
    client.post("/kigaliretail/stock/buy", data={"mode": "new", "product_type": general(), "product_id": "", "name": name, "quantity": qty,
                                                  "unit_cost": cost, "purchased_on": date.today().isoformat(),
                                                  "notes": "Paid cash"})
    return StockMovement.query.filter(StockMovement.kind == "purchase").order_by(StockMovement.id.desc()).first()


def test_stock_purchases_by_date_and_unseen(client, make_user, sign_in):
    make_user()
    sign_in()
    old = _buy(client, "Old nails")
    _buy(client, "New screws")
    old.occurred_on = date.today() - timedelta(days=40)
    SeenMark.query.filter_by(kind="purchase", record_id=old.id).delete()      # the owner's own are seen at once
    db.session.commit()
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)                    # 30 days by default
    listed = page.split('id="purchases"', 1)[1].split("</table>", 1)[0]
    assert "New screws" in listed and "Old nails" not in listed and "Yesterday" in page and "Unseen" in page
    everything = client.get("/kigaliretail/stock/?period=all").get_data(as_text=True).split('id="purchases"', 1)[1]
    assert "Old nails" in everything.split("</table>", 1)[0]
    today = client.get("/kigaliretail/stock/?period=1").get_data(as_text=True)
    purchases = today.split('id="purchases"', 1)[1].split("</table>", 1)[0]
    assert "New screws" in purchases and "Old nails" not in purchases
    unseen = client.get("/kigaliretail/stock/?seen=no&period=all").get_data(as_text=True).split('id="purchases"', 1)[1].split("</table>", 1)[0]
    assert "Old nails" in unseen and "New screws" not in unseen              # only what nobody has seen


def test_orders_by_date_and_unseen(client, make_user, sign_in):
    make_user()
    sign_in()
    _buy(client, "Oil filter", qty="20", cost="10000")
    from app.models import Product

    oil = Product.query.one()
    from tests.business.test_sales import sale_data

    for _ in range(2):
        assert client.post("/kigaliretail/sales/new", data=sale_data([(oil.id, 1, 15000)])).status_code == 302
    jean, diane = Sale.query.order_by(Sale.id).all()
    jean.sold_on = date.today() - timedelta(days=10)
    SeenMark.query.filter_by(kind="sale", record_id=jean.id).delete()         # the owner's own are seen at once
    db.session.commit()
    def orders(url):
        page = client.get(url).get_data(as_text=True)
        return page.split("<table", 1)[1].split("</table>", 1)[0] if "<table" in page else ""

    week = orders("/kigaliretail/sales/?period=7")
    assert diane.invoice_no in week and jean.invoice_no not in week
    assert jean.invoice_no in orders("/kigaliretail/sales/?period=30")
    unseen = orders("/kigaliretail/sales/?seen=no&period=all")
    assert jean.invoice_no in unseen and diane.invoice_no not in unseen
    assert "Unseen · 1" in client.get("/kigaliretail/sales/").get_data(as_text=True)              # within 30 days
    yesterday = orders("/kigaliretail/sales/?period=yesterday")
    assert jean.invoice_no not in yesterday and diane.invoice_no not in yesterday


def test_today_on_the_dashboard_and_finance(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/dashboard/range", data={"range": "1"})
    page = client.get("/kigaliretail/dashboard/").get_data(as_text=True)
    assert "Today, " in page
    assert "Today, " in client.get("/kigaliretail/finance/?period=1").get_data(as_text=True)


def test_finance_kinds_in_a_menu_and_unseen(client, make_user, sign_in):
    make_user()
    sign_in()
    old = _buy(client, "Old nails")
    SeenMark.query.filter_by(kind="purchase", record_id=old.id).delete()
    db.session.commit()
    _buy(client, "New screws")
    page = client.get("/kigaliretail/finance/").get_data(as_text=True)
    assert "Unseen · 1" in page and 'aria-label="Type"' in page
    table = client.get("/kigaliretail/finance/?seen=no").get_data(as_text=True).split("<table", 1)[1].split("</table>", 1)[0]
    assert "Old nails" in table and "New screws" not in table
