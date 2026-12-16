"""The platform deletes a business with all its data — only with its username typed again and the platform password."""
from datetime import date

from app.extensions import db
from app.models import (AuditLog, Business, Employee, Location, Notification, Product, ProductLocation, SalaryPayment,
                        Sale, SaleItem, StockMovement, Transaction, User)
from tests.business.test_finance import add_employee, salary
from tests.test_platform import PASSWORD as PLATFORM_PASSWORD, platform_sign_in
from tests.business.test_stock import purchase

OWNED = (AuditLog, Employee, Location, Notification, Product, ProductLocation, SalaryPayment, Sale, StockMovement,
         Transaction, User)


def busy_business(client, make_user, sign_in):
    """Kigali Retail with a bit of everything: purchases, a sale, a salary, notifications, an audit trail."""
    boss = make_user()
    make_user(username="kevin.n", name="Kevin N")
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(quantity="10"))
    rice = Product.query.filter_by(business_id=boss.business_id).one()
    client.post("/kigaliretail/sales/new", data={"customer": "Walk-in", "sold_on": date.today().isoformat(), "payment": "paid",
                                                 "notes": "Cash", "item_product": rice.id, "item_qty": 2, "item_price": 46000})
    client.post("/kigaliretail/finance/salary", data=salary(add_employee(boss)))
    client.post("/firm/logout")
    return db.session.get(Business, boss.business_id)


def delete(client, username="kigaliretail", typed="kigaliretail", password=PLATFORM_PASSWORD):
    return client.post(f"/altar/businesses/{username}/delete", data={"confirm_username": typed, "password": password})


def test_delete_needs_the_username_and_the_password(client, make_user, sign_in):
    business = busy_business(client, make_user, sign_in)
    platform_sign_in(client)
    res = delete(client, typed="kigaliretai")
    assert res.status_code == 422 and b"That isn&#39;t kigaliretail" in res.data
    res = delete(client, password="wrong-password")
    assert res.status_code == 422 and b"That isn&#39;t your password" in res.data
    assert db.session.get(Business, business.id) is not None and Sale.query.count() == 1


def test_delete_removes_everything_of_that_business_only(app, client, make_user, sign_in):
    other = make_user(business="Kigali Agro", username="eric.n", name="Eric N")
    other_product = Product(business_id=other.business_id, sku="SEED0001", name="Seeds", quantity=5)
    db.session.add(other_product)
    db.session.commit()
    business = busy_business(client, make_user, sign_in)
    assert Sale.query.filter_by(business_id=business.id).count() == 1 and SalaryPayment.query.count() == 1
    platform_sign_in(client)
    app.extensions["mail_outbox"].clear()

    res = delete(client, typed="  KigaliRetail ")                        # case and spaces don't matter
    assert res.status_code == 302
    bid = business.id
    db.session.expire_all()
    assert db.session.get(Business, bid) is None
    for model in OWNED:
        assert model.query.filter_by(business_id=bid).count() == 0, model.__name__
    assert SaleItem.query.count() == 0
    # the other business is untouched
    assert Business.query.filter_by(username="kigaliagro").one() and Product.query.filter_by(name="Seeds").count() == 1
    assert User.query.filter_by(username="eric.n").count() == 1
    # its administrators were told, and nobody can sign in to it any more
    mail = app.extensions["mail_outbox"]
    assert any(m["subject"] == "CountWell One: Kigali Retail has been deleted" for m in mail)
    page = client.get("/altar/", follow_redirects=True).data
    assert b"Kigali Retail was deleted with all its data" in page
    client.post("/altar/logout")
    res = client.post("/firm/login", data={"business": "kigaliretail"})
    assert b"couldn&#39;t find a business" in res.data


def test_business_people_cannot_delete(client, make_user, sign_in):
    make_user()
    sign_in()
    assert delete(client).status_code == 302                             # not the platform: sent to its sign-in
    assert Business.query.count() == 1
