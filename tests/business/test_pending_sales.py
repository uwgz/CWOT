"""Paying for an order. A walk-in customer pays in full at once. A saved partner's order starts unpaid; they pay later
(⋮ › Pay…), in parts if they want, but after each payment at least 75% of the order is paid and what they
still owe (this order and their other part-paid ones) is at most 5,000."""
from datetime import date

from app.extensions import db
from app.models import Partner, Sale, Transaction
from app.routes.business.finance.profit import profit_summary
from tests.business.test_sales import add_product, sale_data


def order(client, product, partner=None, price=100000, qty=2, **fields):
    data = sale_data([(product.id, qty, price)])
    data["partner_id"] = str(partner.id) if partner else ""
    data.update(fields)
    return client.post("/kigaliretail/sales/new", data=data)


def partner(user, name="Huye Traders"):
    p = Partner(business_id=user.business_id, name=name, kind="Customer", phone="0788 123 456")
    db.session.add(p)
    db.session.commit()
    return p


def pay(client, sale, amount, note="MoMo"):
    return client.post(f"/kigaliretail/sales/{sale.ref}/payment",
                       data={"amount": str(amount), "paid_on": date.today().isoformat(), "note": note})


def income(source):
    return sum(t.amount for t in Transaction.query.filter_by(source=source))


def test_a_walk_in_pays_in_full(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=100000)
    sign_in()
    assert order(client, rice).status_code == 302
    sale = Sale.query.one()
    assert sale.customer_name == "Walk-in customer" and sale.pending == 0 and sale.status is None
    assert income("sale") == 200000


def test_a_partner_pays_later(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=100000)
    huye = partner(user)
    sign_in()
    assert order(client, rice, huye).status_code == 302
    sale = Sale.query.one()
    assert (sale.customer_name, sale.partner_id, sale.pending, sale.status) == ("Huye Traders", huye.id, 200000, "received")
    assert income("sale") == 0                                                  # cash: nothing came in yet
    assert profit_summary(user.business_id)["sales"] == 200000                 # profit: the whole order


def test_each_payment_leaves_at_least_75_percent_paid(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=2)                               # 20,000
    sale = Sale.query.one()
    res = pay(client, sale, 14000)                                              # 70%: too little
    assert res.status_code == 422 and b"at least 75% of the order must be paid" in res.data
    assert b"15,000" in res.data                                                # what would be enough
    assert pay(client, sale, 15000).status_code == 302                          # 75%, 5,000 owed
    sale = db.session.get(Sale, sale.id)
    assert sale.pending == 5000 and sale.pay_state == "part"
    assert pay(client, sale, 5000).status_code == 302
    assert db.session.get(Sale, sale.id).pending == 0
    assert pay(client, sale, 1).status_code == 422                              # nothing left to pay


def test_a_partner_owes_at_most_5000(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=20, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=2)                               # 20,000
    order(client, rice, huye, price=10000, qty=2)                               # 20,000
    first, second = Sale.query.order_by(Sale.id).all()
    assert pay(client, first, 16000).status_code == 302                         # owes 4,000
    res = pay(client, second, 15000)                                            # 75%, but would owe 4,000 + 5,000
    assert res.status_code == 422 and b"can owe at most 5,000 RWF" in res.data and b"19,000" in res.data
    assert pay(client, second, 19000).status_code == 302                        # owes 4,000 + 1,000
    assert db.session.get(Sale, second.id).pending == 1000


def test_payment_needs_a_note(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=1)
    sale = Sale.query.one()
    assert pay(client, sale, 10000, note="").status_code == 422
    assert pay(client, sale, 10000).status_code == 302
    tx = Transaction.query.filter_by(source="sale_payment").one()
    assert tx.category == "Sales" and tx.description == f"Payment for {sale.invoice_no} — MoMo"


def test_deleting_an_order_removes_its_payments(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=1)
    sale = Sale.query.one()
    pay(client, sale, 8000)
    client.post(f"/kigaliretail/sales/{sale.ref}/delete")
    assert Transaction.query.filter(Transaction.source.in_(("sale", "sale_payment"))).count() == 0
