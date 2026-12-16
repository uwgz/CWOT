"""Page addresses use unique names, not numbers: business username, employee username, SKU, sale number.
(Old addresses with numbers still work — the other tests use them.)"""
from app.extensions import db
from app.models import Business, Employee, Product, Role, Sale, User
from tests.test_platform import platform_sign_in
from tests.business.test_sales import add_product, sale_data


def test_addresses_use_names(make_user):
    boss = make_user()
    rice = add_product(boss, sku="RICE4821")
    e = Employee(business_id=boss.business_id, user_id=boss.id, first_name="Jody", last_name="D", job_title="Owner")
    db.session.add(e)
    db.session.commit()
    assert e.ref == "jody.d" and rice.ref == "RICE4821" and boss.business.ref == "kigaliretail"


def test_name_addresses_work(client, make_user, sign_in):
    boss = make_user()
    rice = add_product(boss, sku="RICE4821")
    kevin = make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    e = Employee(business_id=boss.business_id, user_id=kevin.id, first_name="Kevin", last_name="N", job_title="Cashier")
    db.session.add(e)
    db.session.commit()
    sign_in()
    assert client.post("/kigaliretail/stock/rice4821/price", data={"selling_price": "50000"}).status_code == 302   # any case
    assert db.session.get(Product, rice.id).selling_price == 50000
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 50000)]))
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 50000)]))
    first, second = Sale.query.order_by(Sale.number).all()
    assert client.post(f"/kigaliretail/sales/{first.txn_no}/delete").status_code == 302
    assert client.post("/kigaliretail/sales/INV-00001/delete").status_code == 404           # only S-INV numbers
    assert client.post(f"/kigaliretail/sales/{second.txn_no.lower()}/delete").status_code == 302   # S-INV-12
    assert Sale.query.count() == 0
    assert client.post("/kigaliretail/employees/kevin.n/status", data={"status": "inactive"}).status_code == 302
    assert db.session.get(User, kevin.id).is_active_account is False
    assert client.post("/kigaliretail/employees/nobody/status", data={"status": "inactive"}).status_code == 404
    assert client.post("/kigaliretail/stock/NOPE0000/price", data={"selling_price": "1"}).status_code == 404


def test_platform_uses_business_usernames(client, make_user):
    make_user()
    platform_sign_in(client)
    page = client.get("/altar/").data
    assert b"/altar/businesses/kigaliretail/active" in page and b"?business=kigaliretail" in page
    client.post("/altar/businesses/kigaliretail/active")
    assert not Business.query.filter_by(username="kigaliretail").one().is_active
    assert client.post("/altar/businesses/nosuchshop/active").status_code == 404


def test_pages_link_with_names(client, make_user, sign_in):
    boss = make_user()
    add_product(boss, sku="SUGA0001", name="Sugar 1kg")
    sign_in()
    assert b"/kigaliretail/stock/SUGA0001/price" in client.get("/kigaliretail/stock/").data
