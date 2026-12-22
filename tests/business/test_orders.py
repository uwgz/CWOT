"""Orders and customers: the Customers page; an order's customer (walk-in or a known customer, kept for good); delivery
steps (Received → Picked → On the way → Delivered) that email the customer, the first with the receipt; the menu."""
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


def test_an_order_keeps_its_customer(client, make_user, sign_in):
    """There is no Change customer: an order sold to someone stays theirs (and Edit order keeps it too)."""
    user = make_user()
    rice = add_product(user)
    aline = Partner(business_id=user.business_id, name="Mama Aline", kind="Customer", phone="0788 222 333")
    one = Partner(business_id=user.business_id, name="One Transport LTD", kind="Customer")
    db.session.add_all([aline, one])
    db.session.commit()
    sign_in()
    order(client, rice, aline)
    sale = Sale.query.one()
    assert sale.customer_name == "Mama Aline" and sale.partner.phone == "0788 222 333"
    assert client.post(f"/kigaliretail/sales/{sale.ref}/customer", data={"partner_id": str(one.id)}).status_code == 404
    edit = sale_data([(rice.id, 1, 46000)], partner_id=str(one.id))                       # an administrator's edit
    client.post(f"/kigaliretail/sales/{sale.ref}/edit", data=edit)
    assert db.session.get(Sale, sale.id).customer_name == "Mama Aline"


def test_a_known_customer_gets_the_receipt_by_email(app, client, make_user, sign_in):
    """Their order is received: the email has the 58 mm receipt attached (a walk-in gets nothing)."""
    user = make_user()
    rice = add_product(user)
    one = Partner(business_id=user.business_id, name="One Transport LTD", kind="Customer",
                  email="orders@onetransport.example")
    db.session.add(one)
    db.session.commit()
    sign_in()
    outbox(app).clear()
    order(client, rice)                                                           # a walk-in: no email
    assert outbox(app) == []
    order(client, rice, one)
    sale = Sale.query.filter_by(partner_id=one.id).one()
    mail = outbox(app)[-1]
    assert mail["to"] == "orders@onetransport.example" and mail["attachments"] == [f"Receipt {sale.invoice_no}.pdf"]
    assert "Your receipt is attached" in mail["text"]
    from app.routes.business.sales.orders import receipt_attachment
    name, data, _main, _sub = receipt_attachment(sale, user.business)
    assert data[:4] == b"%PDF" and b"MediaBox [ 0 0 164.4" in data                   # 58 mm wide
    client.post(f"/kigaliretail/sales/{sale.ref}/status", data={"status": "picked"})
    assert outbox(app)[-1]["attachments"] == []                                    # only the first email


def test_a_walk_in_order_has_no_steps(client, make_user, sign_in):
    """Handed over at the counter: Change status is greyed in the menu and refused by the server."""
    user = make_user()
    rice = add_product(user)
    sign_in()
    order(client, rice)
    sale = Sale.query.one()
    page = client.get("/kigaliretail/sales/").get_data(as_text=True)
    assert "A walk-in order is handed over at the counter: it has no steps." in page and "data-disabled" in page
    res = client.post(f"/kigaliretail/sales/{sale.ref}/status", data={"status": "delivered"}, follow_redirects=True)
    assert b"walk-in order" in res.data
    assert db.session.get(Sale, sale.id).status is None and OrderStep.query.count() == 0


def test_the_order_pop_up_sends_the_customer_once(client, make_user, sign_in):
    """The pop-up's customer list is the only partner_id on the page (a second, empty one made every order a walk-in)."""
    make_user()
    sign_in()
    page = client.get("/kigaliretail/sales/").get_data(as_text=True)
    modal = page[page.index('id="saleModal"'):]
    modal = modal[:modal.index("</form>")]
    assert modal.count('name="partner_id"') == 1 and '<select name="partner_id"' in modal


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
