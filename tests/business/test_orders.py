"""Orders and customers: the Customers page; an order's customer (walk-in, a typed name or a known customer, changed
later); delivery steps (Received → Picked → On the way → Delivered) that email the customer; the right-click menu."""
from app.extensions import db
from app.models import OrderStep, Partner, Role, Sale
from tests.business.test_sales import add_product, sale_data

PARTNERS = "/kigaliretail/partners/"


def order(client, product, partner=None, qty=1, **fields):
    data = sale_data([(product.id, qty, 46000)])
    data["partner_id"] = str(partner.id) if partner else ""
    data.update(fields)
    return client.post("/kigaliretail/sales/new", data=data)


def outbox(app):
    return app.extensions.setdefault("mail_outbox", [])


def test_customers_page_add_edit_remove(client, make_user, sign_in):
    make_user()
    make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    make_user(username="mia.m", role=Role.MANAGER, name="Mia M")
    sign_in()
    res = client.post(PARTNERS + "save", data={"name": "One  Transport LTD", "phone": "0788 123 456",
                                                "email": "Orders@OneTransport.example", "address": "Kimironko, stall 14",
                                                "note": "Orders every Monday"})
    assert res.status_code == 302 and res.headers["Location"].endswith(PARTNERS)
    p = Partner.query.one()
    assert (p.name, p.kind, p.phone, p.email, p.address) == ("One Transport LTD", "Customer", "0788 123 456",
                                                             "orders@onetransport.example", "Kimironko, stall 14")
    page = client.get(PARTNERS).get_data(as_text=True)
    assert "One Transport LTD" in page and "orders@onetransport.example" in page and "Kimironko, stall 14" in page
    assert "Customers" in page and "Partners" not in page
    assert "One Transport LTD" not in client.get("/kigaliretail/org-chart/").get_data(as_text=True)   # not on the chart
    assert client.post(PARTNERS + "save", data={"name": "X", "email": "not-an-email"}).status_code == 422
    client.post(PARTNERS + f"{p.id}/save", data={"name": "One Transport LTD", "phone": "", "email": "",
                                                  "address": "", "note": "Buys cement"})
    assert db.session.get(Partner, p.id).email is None
    assert client.get(PARTNERS + "?q=transport").status_code == 200

    client.post("/firm/logout")
    sign_in(username="mia.m")                                                     # managers add and change …
    assert client.post(PARTNERS + "save", data={"name": "Mama Aline", "note": "Buys rice"}).status_code == 302
    assert client.post(PARTNERS + f"{p.id}/delete").status_code == 403           # … administrators remove

    client.post("/firm/logout")
    sign_in(username="eric.n")
    assert client.get(PARTNERS).status_code == 200                                  # staff can look …
    assert client.post(PARTNERS + "save", data={"name": "Y", "note": "Z"}).status_code == 403   # … not change
    assert client.post(PARTNERS + f"{p.id}/delete").status_code == 403


def test_an_order_for_a_partner_is_delivered_step_by_step_with_emails(app, client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    one = Partner(business_id=user.business_id, name="One Transport LTD", kind="Customer",
                  email="orders@onetransport.example", address="Kimironko, stall 14")
    db.session.add(one)
    db.session.commit()
    sign_in()
    outbox(app).clear()
    res = order(client, rice, one, paid_now="41000")                                   # a known customer: 5,000 later
    assert res.status_code == 302
    sale = Sale.query.one()
    assert sale.customer_name == "One Transport LTD" and sale.partner_id == one.id
    assert sale.status == "received" and sale.deliver_to == "Kimironko, stall 14"         # the customer's address
    assert sale.pay_state == "part" and sale.pending == 5000
    mails = outbox(app)
    assert len(mails) == 1 and mails[0]["to"] == "orders@onetransport.example" and "is received" in mails[0]["subject"]

    for step, words in (("picked", "is picked"), ("on_the_way", "is on the way"), ("delivered", "is delivered")):
        assert client.post(f"/kigaliretail/sales/{sale.ref}/status", data={"status": step}).status_code == 302
        assert words in outbox(app)[-1]["subject"]
    sale = db.session.get(Sale, sale.id)
    assert sale.status == "delivered" and [s.status for s in sale.steps] == ["received", "picked", "on_the_way", "delivered"]
    assert all(s.emailed_to == "orders@onetransport.example" and s.user_id for s in sale.steps)
    assert "Still to pay" in outbox(app)[-1]["text"]                                      # paid at any step, not yet
    client.post(f"/kigaliretail/sales/{sale.ref}/status", data={"status": "delivered"})  # already there: no new step
    client.post(f"/kigaliretail/sales/{sale.ref}/status", data={"status": "lost"})       # not a step
    assert OrderStep.query.count() == 4 and len(outbox(app)) == 4

    client.post(f"/kigaliretail/sales/{sale.ref}/payment", data={"amount": "5000", "paid_on": sale.sold_on.isoformat(), "note": "MoMo"})
    assert db.session.get(Sale, sale.id).pay_state == "paid"
    page = client.get("/kigaliretail/sales/?step=delivered").get_data(as_text=True)
    assert sale.invoice_no in page and "Delivered" in page


def test_a_counter_order_has_no_steps_and_no_emails(app, client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    sign_in()
    outbox(app).clear()
    order(client, rice)
    sale = Sale.query.one()
    assert sale.status is None and sale.step == "delivered" and sale.customer_name == "Walk-in customer"
    assert sale.steps == [] and outbox(app) == []
    page = client.get("/kigaliretail/sales/").get_data(as_text=True)
    assert "Handed over" in page and 'class="row-actions"' in page and "data-submenu" in page   # the menu's items
    assert "row-menu.js" in page
    assert sale.invoice_no not in client.get("/kigaliretail/sales/?step=open").get_data(as_text=True).split("<tbody>")[-1]


def test_change_customer_later(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    aline = Partner(business_id=user.business_id, name="Mama Aline", kind="Customer", phone="0788 222 333")
    db.session.add(aline)
    db.session.commit()
    sign_in()
    order(client, rice)                                                          # a walk-in
    sale = Sale.query.one()
    client.post(f"/kigaliretail/sales/{sale.ref}/customer", data={"partner_id": str(aline.id)})
    sale = db.session.get(Sale, sale.id)
    assert sale.customer_name == "Mama Aline" and sale.partner.phone == "0788 222 333"
    from app.routes.business.sales.services import sale_transaction
    assert sale_transaction(sale).party == "Mama Aline"                                            # Finance follows
    client.post(f"/kigaliretail/sales/{sale.ref}/customer", data={"partner_id": ""})               # back to walk-in
    assert db.session.get(Sale, sale.id).customer_name == "Walk-in customer"


def test_an_unpaid_order_cant_go_back_to_walk_in(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    aline = Partner(business_id=user.business_id, name="Mama Aline", kind="Customer")
    db.session.add(aline)
    db.session.commit()
    sign_in()
    order(client, rice, aline, paid_now="41000")                                   # 5,000 still to pay
    sale = Sale.query.one()
    client.post(f"/kigaliretail/sales/{sale.ref}/customer", data={"partner_id": ""})
    assert db.session.get(Sale, sale.id).customer_name == "Mama Aline"


def test_staff_move_the_steps(client, make_user, sign_in):
    user = make_user()
    make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    rice = add_product(user)
    aline = Partner(business_id=user.business_id, name="Mama Aline", kind="Customer", address="Remera")
    db.session.add(aline)
    db.session.commit()
    sign_in()
    order(client, rice, aline)
    sale = Sale.query.one()
    client.post("/firm/logout")
    sign_in(username="eric.n")
    assert client.post(f"/kigaliretail/sales/{sale.ref}/status", data={"status": "picked"}).status_code == 302
    assert db.session.get(Sale, sale.id).status == "picked"
    assert client.post(f"/kigaliretail/sales/{sale.ref}/delete").status_code == 403                 # deleting: admins
