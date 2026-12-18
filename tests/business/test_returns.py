"""Returns (app/routes/business/stock/returns.py): a customer brings items back, items go back to a supplier.
Money back, always; the sale or purchase stays as it was; only who recorded it, or an administrator."""
from datetime import date, timedelta

from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import Product, Role, Sale, StockMovement, StockReturn, Transaction
from app.routes.business.finance.profit import profit_summary
from tests.business.test_pending_sales import order, partner, pay
from tests.business.test_sales import add_product, sale_data
from tests.business.test_stock import purchase

B = "/kigaliretail"
TODAY = date.today().isoformat()


def sell(client, product, qty=10, price=46000):
    assert client.post(B + "/sales/new", data=sale_data([(product.id, qty, price)])).status_code == 302
    return Sale.query.order_by(Sale.id.desc()).first()


def give_back(client, sale, qty, reason="Damaged", day=TODAY):
    data = MultiDict({"occurred_on": day, "reason": reason})
    for item in sale.items:
        data.add("item_id", str(item.id))
        data.add("item_qty", str(qty))
    return client.post(f"{B}/sales/{sale.ref}/return", data=data)


def test_a_customer_brings_items_back(client, make_user, sign_in):
    user = make_user()
    sign_in()
    rice = add_product(user, qty=50, cost=38000)
    sale = sell(client, rice)
    assert give_back(client, sale, 2).status_code == 302
    ret = StockReturn.query.one()
    assert ret.txn_no == "R-S-01" and ret.kind == "sale" and ret.quantity == 2 and ret.refund == 92_000
    assert db.session.get(Product, rice.id).quantity == 42
    back = StockMovement.query.filter_by(kind="sale_return").one()
    assert back.quantity == 2 and back.total_cost == 76_000 and back.txn_no == "R-S-01"        # at what they cost when sold
    tx = Transaction.query.filter_by(source="sale_return").one()
    assert tx.kind == "refund" and tx.amount == 92_000 and tx.category == "Sales returns" and tx.txn_no == "R-S-01"
    p = profit_summary(user.business_id)
    assert p["sales"] == 460_000 - 92_000 and p["cogs"] == 380_000 - 76_000 and p["returns"] == 92_000
    assert dict(p["running"]).get("Sales returns") is None                  # not a running cost: sales went down
    page = client.get(B + "/sales/").data.decode()
    assert "2 returned" in page and "R-S-01" in page


def test_no_more_than_was_sold_and_the_sale_is_then_fixed(client, make_user, sign_in):
    user = make_user()
    sign_in()
    sale = sell(client, add_product(user, qty=50), qty=3)
    give_back(client, sale, 2)
    res = give_back(client, sale, 2)
    assert res.status_code == 422 and b"at most 1." in res.data
    assert StockReturn.query.count() == 1
    res = client.post(f"{B}/sales/{sale.ref}/delete", follow_redirects=True)          # items came back: the password first
    assert b"That password isn" in res.data and db.session.get(Sale, sale.id) is not None


def test_a_reason_and_a_sensible_date(client, make_user, sign_in):
    user = make_user()
    sign_in()
    sale = sell(client, add_product(user, qty=50))
    assert give_back(client, sale, 1, reason="").status_code == 422
    early = (date.today() - timedelta(days=3)).isoformat()
    sale.sold_on = date.today()
    db.session.commit()
    assert give_back(client, sale, 1, day=early).status_code == 422
    assert StockReturn.query.count() == 0


def test_only_who_recorded_it_or_an_administrator(client, make_user, sign_in):
    user = make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    make_user(username="eric.m", role=Role.STAFF, name="Eric M")
    rice = add_product(user, qty=50)
    sign_in(username="kevin.n")
    sale = sell(client, rice, qty=5)
    client.post("/firm/logout")
    sign_in(username="eric.m")
    assert give_back(client, sale, 1).status_code == 403                   # not his sale
    client.post("/firm/logout")
    sign_in(username="kevin.n")
    assert give_back(client, sale, 1).status_code == 302                   # his own
    client.post("/firm/logout")
    sign_in()
    assert give_back(client, sale, 1).status_code == 302                   # an administrator
    assert StockReturn.query.count() == 2


def test_items_go_back_to_the_supplier(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post(B + "/stock/buy", data=purchase(quantity="100", unit_cost="38000"))
    bought = StockMovement.query.filter_by(kind="purchase").one()
    res = client.post(f"{B}/stock/purchases/{bought.id}/return", data={"quantity": "5", "occurred_on": TODAY, "reason": "Damaged"})
    assert res.status_code == 302
    ret = StockReturn.query.one()
    assert ret.txn_no == "R-P-01" and ret.kind == "purchase" and ret.refund == 190_000
    rice = Product.query.one()
    assert rice.quantity == 95 and rice.stock_value == 95 * 38_000
    tx = Transaction.query.filter_by(source="purchase_return").one()
    assert tx.kind == "refund_in" and tx.amount == 190_000 and tx.category == "Purchase returns"
    p = profit_summary(user.business_id)
    assert p["other_income_total"] == 0 and p["net"] == 0                  # undoes part of a purchase: no profit
    # no more than what is left of it; the purchase can't be edited any more
    res = client.post(f"{B}/stock/purchases/{bought.id}/return", data={"quantity": "96", "occurred_on": TODAY, "reason": "Expired"})
    assert res.status_code == 422 and b"At most 95." in res.data
    res = client.post(f"{B}/stock/purchases/{bought.id}/delete", follow_redirects=True)
    assert b"can no longer be changed or deleted" in res.data
    assert "5 sent back" in client.get(B + "/stock/").data.decode()


def test_a_purchase_goes_back_at_what_was_paid_not_the_average(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(B + "/stock/buy", data=purchase(quantity="10", unit_cost="100"))
    rice = Product.query.one()
    client.post(B + "/stock/buy", data=purchase(mode="refill", product_id=str(rice.id), name="", quantity="10", unit_cost="120"))
    dear = StockMovement.query.filter_by(kind="purchase", unit_cost=120).one()
    client.post(f"{B}/stock/purchases/{dear.id}/return", data={"quantity": "5", "occurred_on": TODAY, "reason": "Wrong item"})
    rice = db.session.get(Product, rice.id)
    assert rice.quantity == 15 and rice.stock_value == 2_200 - 600            # the 5 left at 120 each, not at 110


def test_the_windows_app_returns_with_the_websites_forms(client, make_user):
    from tests.test_api import api_sign_in, get
    from tests.test_api_pages import post

    user = make_user()
    rice = add_product(user, qty=50)
    token = api_sign_in(client)
    post(client, "/sales", token, {"customer": "Jean Habimana", "date": TODAY, "notes": "Cash", "payment": "paid",
                                   "lines": [{"product_id": rice.id, "quantity": 4, "unit_price": 46000}]})
    row = get(client, "/sales", token).get_json()["sales"][0]
    assert row["can_return"] is True and row["return_lines"][0]["sold"] == 4 and row["returned"] is None
    res = post(client, f"/web/sales/{row['ref']}/return", token, {"item_id": [row["return_lines"][0]["id"]], "item_qty": [9],
                                                                  "occurred_on": TODAY, "reason": "Damaged"}).get_json()
    assert res["ok"] is False and "at most" in res["errors"]["return_error"]
    res = post(client, f"/web/sales/{row['ref']}/return", token, {"item_id": [row["return_lines"][0]["id"]], "item_qty": [1],
                                                                  "occurred_on": TODAY, "reason": "Damaged"}).get_json()
    assert res["ok"] is True
    assert get(client, "/sales", token).get_json()["sales"][0]["returned"]["quantity"] == 1


def test_a_sale_not_fully_paid_takes_the_return_off_what_is_owed_first(client, make_user, sign_in):
    """No cash back for money never received: the return comes off what the customer still owes, then the rest."""
    user = make_user()
    sign_in()
    rice = add_product(user, qty=50, cost=38000)
    huye = partner(user)
    order(client, rice, huye, price=46000, qty=4)                                    # 184,000, nothing paid yet
    sale = Sale.query.one()
    assert pay(client, sale, 179_000).status_code == 302                             # 5,000 still owed
    give_back(client, sale, 2)                                    # 92,000 worth: 5,000 off the debt, 87,000 in cash
    ret = StockReturn.query.one()
    assert ret.refund == 92_000 and ret.credited == 5_000
    assert db.session.get(Sale, sale.id).pending == 0
    assert Transaction.query.filter_by(source="sale_return").one().amount == 87_000
    p = profit_summary(user.business_id)
    assert p["sales"] == 184_000 - 92_000 and p["returns"] == 92_000


def test_profit_by_product_counts_returns_off_their_product(client, make_user, sign_in):
    from app.routes.business.finance.profit import profit_by_product

    user = make_user()
    sign_in()
    rice = add_product(user, qty=50, cost=38000)
    sale = sell(client, rice, qty=10)
    give_back(client, sale, 4)
    row = profit_by_product(user.business_id)[0]
    assert row["quantity"] == 6 and row["revenue"] == 6 * 46_000 and row["cost"] == 6 * 38_000


def test_sending_the_dearer_items_back_after_selling_never_leaves_value_without_stock(client, make_user, sign_in):
    """Bought 10 at 100 and 10 at 200, sold 10 at the average (150), sent the 200 ones back: nothing is left, so
    the stock is worth 0 (not −500) and the sale carries what those items really cost (1,000): bought = COGS + V +
    what went back."""
    make_user()
    sign_in()
    client.post(B + "/stock/buy", data=purchase(quantity="10", unit_cost="100"))
    rice = Product.query.one()
    client.post(B + "/stock/buy", data=purchase(mode="refill", product_id=str(rice.id), name="", quantity="10", unit_cost="200"))
    assert client.post(B + "/sales/new", data=sale_data([(rice.id, 10, 300)])).status_code == 302
    dear = StockMovement.query.filter_by(kind="purchase", unit_cost=200).one()
    res = client.post(f"{B}/stock/purchases/{dear.id}/return", data={"quantity": "10", "occurred_on": TODAY, "reason": "Wrong item"})
    assert res.status_code == 302
    rice = db.session.get(Product, rice.id)
    assert rice.quantity == 0 and rice.stock_value == 0
    sold = StockMovement.query.filter_by(kind="sale").one()
    assert sold.total_cost == 1_000
    assert StockReturn.query.one().refund == 2_000
    p = profit_summary(rice.business_id)
    assert p["cogs"] == 1_000 and p["gross"] == 3_000 - 1_000


def test_a_purchase_sent_back_bit_by_bit_gives_back_exactly_what_was_paid(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(B + "/stock/buy", data=purchase(quantity="3", unit_cost="333"))
    bought = StockMovement.query.filter_by(kind="purchase").one()
    bought.total_cost = 1_000                    # (paid 1,000 for 3: as recorded before unit costs were whole)
    db.session.commit()
    for _ in range(3):
        client.post(f"{B}/stock/purchases/{bought.id}/return", data={"quantity": "1", "occurred_on": TODAY, "reason": "Expired"})
    assert sum(r.refund for r in StockReturn.query.all()) == 1_000


def test_an_order_with_returns_is_deleted_with_its_password_as_if_never_made(client, make_user, sign_in):
    from tests.conftest import PASSWORD

    user = make_user()
    sign_in()
    rice = add_product(user, qty=50, cost=38000)
    before = profit_summary(user.business_id)
    sale = sell(client, rice, qty=3)
    give_back(client, sale, 3)                                    # everything came back
    assert db.session.get(Product, rice.id).quantity == 50
    page = client.get(B + "/sales/").get_data(as_text=True)
    assert 'data-delete-order=' in page and 'id="deleteOrderModal"' in page
    res = client.post(f"{B}/sales/{sale.ref}/delete", data={"password": "wrong"}, follow_redirects=True)
    assert b"That password isn" in res.data and db.session.get(Sale, sale.id) is not None
    res = client.post(f"{B}/sales/{sale.ref}/delete", data={"password": PASSWORD}, follow_redirects=True)
    assert b"deleted, with its returns" in res.data
    assert Sale.query.count() == 0 and StockReturn.query.count() == 0
    assert Transaction.query.filter(Transaction.kind.in_(("sale", "refund"))).count() == 0
    assert StockMovement.query.filter(StockMovement.kind.in_(("sale", "sale_return"))).count() == 0
    assert db.session.get(Product, rice.id).quantity == 50 and db.session.get(Product, rice.id).stock_value == 50 * 38000
    after = profit_summary(user.business_id)
    assert (after["sales"], after["returns"], after["cogs"], after["net"]) == (before["sales"], before["returns"], before["cogs"], before["net"])


def test_part_returned_order_deleted_puts_only_what_was_still_out_back(client, make_user, sign_in):
    from tests.conftest import PASSWORD

    user = make_user()
    sign_in()
    rice = add_product(user, qty=50, cost=38000)
    sale = sell(client, rice, qty=5)
    give_back(client, sale, 2)
    assert db.session.get(Product, rice.id).quantity == 47
    client.post(f"{B}/sales/{sale.ref}/delete", data={"password": PASSWORD})
    assert db.session.get(Product, rice.id).quantity == 50 and StockReturn.query.count() == 0


def test_a_return_reason_comes_from_the_list(client, make_user, sign_in):
    user = make_user()
    sign_in()
    sale = sell(client, add_product(user, qty=50), qty=3)
    res = give_back(client, sale, 1, reason="Because")
    assert res.status_code == 422 and StockReturn.query.count() == 0
    page = client.get(B + "/sales/").get_data(as_text=True)
    assert '<select name="reason" class="input" id="retReason" required>' in page and '<option value="Wrong item">' in page
