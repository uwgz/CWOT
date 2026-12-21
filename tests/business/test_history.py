"""⋮ › History (app/utils/history.py): an order's and a purchase's story — when, who, what changed."""
from app.extensions import db
from app.models import Partner, RecordEvent, Sale, StockMovement
from tests.business.test_orders import order
from tests.business.test_review import edit_purchase
from tests.business.test_sales import add_product
from tests.business.test_stock import purchase

B = "/kigaliretail"


def test_an_orders_history(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    one = Partner(business_id=user.business_id, name="One Transport LTD", kind="Customer")
    aline = Partner(business_id=user.business_id, name="Mama Aline", kind="Customer")
    db.session.add_all([one, aline])
    db.session.commit()
    sign_in()
    order(client, rice, one, paid_now="41000")                                          # 5,000 to pay later
    sale = Sale.query.one()
    client.post(f"{B}/sales/{sale.ref}/status", data={"status": "picked"})
    client.post(f"{B}/sales/{sale.ref}/payment", data={"amount": "5000", "paid_on": sale.sold_on.isoformat(), "note": "MoMo"})
    client.post(f"{B}/sales/{sale.ref}/customer", data={"partner_id": str(aline.id)})
    assert RecordEvent.query.filter_by(kind="order", record_id=sale.id, action="customer").count() == 1

    res = client.get(f"{B}/sales/{sale.ref}/history")
    assert res.status_code == 200
    page = res.get_data(as_text=True)
    for words in ("Order created", "Status: Received", "Status changed from Received to Picked", "Payment received: 5,000",
                  "MoMo", "Customer changed from One Transport LTD to Mama Aline", "Jody D"):
        assert words in page, words
    assert page.index("Customer changed") < page.index("Order created")              # newest first

    menu = client.get(f"{B}/sales/").get_data(as_text=True)
    assert f'data-history="/kigaliretail/sales/{sale.ref}/history"' in menu and 'id="historyModal"' in menu

    client.post(f"{B}/sales/{sale.ref}/delete")
    assert RecordEvent.query.count() == 0                                            # deleted with the order


def test_a_purchases_history_shows_each_change(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(f"{B}/stock/buy", data=purchase(quantity="10", unit_cost="100"))
    move = StockMovement.query.filter_by(kind="purchase").one()
    client.post(f"{B}/stock/purchases/{move.id}/edit", data=edit_purchase(quantity="12", unit_cost="100"))
    page = client.get(f"{B}/stock/purchases/{move.id}/history").get_data(as_text=True)
    assert "Purchase recorded" in page and "Purchase changed" in page and "Quantity" in page
    assert "<s" in page and "12" in page                                             # before → after
    assert client.get(f"{B}/stock/purchases/999/history").status_code == 404
