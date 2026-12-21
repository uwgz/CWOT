"""Paying for an order. A walk-in customer pays in full at once. A known customer (Customers page) may leave part to
pay later (Paid now when ordering, then ⋮ › Pay…), but what is left on an order is at most 25% of it and what they owe
on all their orders together is at most 5,000 (Settings → Known customers changes both)."""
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


def test_a_walk_in_cannot_pay_later(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    sign_in()
    order(client, rice, price=10000, qty=1, paid_now="5000")             # (ignored: a walk-in pays in full)
    assert Sale.query.one().pending == 0


def test_a_known_customer_pays_in_full_unless_told(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    assert order(client, rice, huye, price=10000, qty=2).status_code == 302
    sale = Sale.query.one()
    assert (sale.customer_name, sale.partner_id, sale.pending, sale.status) == ("Huye Traders", huye.id, 0, "received")


def test_a_known_customer_leaves_at_most_25_percent(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    res = order(client, rice, huye, price=10000, qty=2, paid_now="14000")      # 20,000: 30% left
    assert res.status_code == 422 and b"at most 25% of the order can be paid later" in res.data and b"15,000" in res.data
    assert Sale.query.count() == 0
    assert order(client, rice, huye, price=10000, qty=2, paid_now="15000").status_code == 302
    sale = Sale.query.one()
    assert sale.pending == 5000 and income("sale") == 15000
    assert profit_summary(user.business_id)["sales"] == 20000                  # profit: the whole order


def test_a_known_customer_owes_at_most_5000(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=20, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=2, paid_now="16000")            # owes 4,000
    res = order(client, rice, huye, price=10000, qty=2, paid_now="15000")      # 25%, but would owe 4,000 + 5,000
    assert res.status_code == 422 and b"can owe at most 5,000 RWF" in res.data and b"19,000" in res.data
    assert order(client, rice, huye, price=10000, qty=2, paid_now="19000").status_code == 302
    assert sum(s.pending for s in Sale.query) == 5000


def test_payments_keep_the_limits(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=2, paid_now="15000")            # 5,000 left
    sale = Sale.query.one()
    assert pay(client, sale, 2000).status_code == 302                          # 3,000 left
    assert db.session.get(Sale, sale.id).pending == 3000
    assert pay(client, sale, 3000).status_code == 302
    assert db.session.get(Sale, sale.id).pending == 0
    assert pay(client, sale, 1).status_code == 422                              # nothing left to pay


def test_the_limits_are_set_in_settings(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    client.post("/kigaliretail/settings/known-customers", data={"share": "50", "most": "8,000"})
    company = user.business.company
    assert (company.credit_share, company.credit_most) == (50, 8000)
    assert order(client, rice, huye, price=10000, qty=2, paid_now="12000").status_code == 302     # 8,000 left
    page = client.get("/kigaliretail/settings/").get_data(as_text=True)
    assert "Known customers" in page and "50%" in page and "8,000" in page
    client.post("/kigaliretail/settings/known-customers", data={"share": "0", "most": "0"})
    res = order(client, rice, huye, price=10000, qty=1, paid_now="9000")
    assert res.status_code == 422                                               # 0: every order paid in full


def test_payment_needs_a_note(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=2, paid_now="15000")
    sale = Sale.query.one()
    assert pay(client, sale, 5000, note="").status_code == 422
    assert pay(client, sale, 5000).status_code == 302
    tx = Transaction.query.filter_by(source="sale_payment").one()
    assert tx.category == "Sales" and tx.description == f"Payment for {sale.invoice_no} — MoMo"


def test_deleting_an_order_removes_its_payments(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=2, paid_now="15000")
    sale = Sale.query.one()
    pay(client, sale, 2000)
    client.post(f"/kigaliretail/sales/{sale.ref}/delete")
    assert Transaction.query.filter(Transaction.source.in_(("sale", "sale_payment"))).count() == 0


def test_the_customers_page_shows_what_each_owes(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10, price=10000)
    huye = partner(user)
    sign_in()
    order(client, rice, huye, price=10000, qty=2, paid_now="16000")
    page = client.get("/kigaliretail/partners/").get_data(as_text=True)
    assert "Customers" in page and "Huye Traders" in page and "4,000" in page and "Owes" in page
