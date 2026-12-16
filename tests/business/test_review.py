"""Step 12: the "seen" eye, administrators editing / deleting records, deleting notifications, partners."""
from datetime import date

from flask import g

from app.extensions import db
from app.models import (Employee, Notification, Product, Role, SalaryPayment, Sale, SeenMark, StockMovement,
                        Transaction, User)
from app.models.mixins import utcnow
from app.routes.business.notifications.services import sync_alerts
from tests.conftest import PASSWORD, take_code
from tests.business.test_sales import add_product, sale_data
from tests.business.test_stock import purchase


class As:
    """Another person's browser. The tests keep one app context open, and Flask-Login caches the signed-in
    user in it (flask.g), so forget that cache around every request — in the real app each request starts fresh."""

    def __init__(self, client):
        self.client = client

    def _call(self, method, *args, **kwargs):
        g.pop("_login_user", None)
        try:
            return getattr(self.client, method)(*args, **kwargs)
        finally:
            g.pop("_login_user", None)

    def get(self, *args, **kwargs):
        return self._call("get", *args, **kwargs)

    def post(self, *args, **kwargs):
        return self._call("post", *args, **kwargs)


def login(app, username, business="kigaliretail"):
    """A separate browser for another person."""
    person = As(app.test_client())
    person.post("/firm/login", data={"business": business})
    person.post(f"/{business}/login/", data={"username": username, "password": PASSWORD})
    person.post(f"/{business}/login/code/", data={"code": take_code()})
    return person


def team(make_user):
    admin = make_user()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline Uwase")
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin Ndayisaba")
    return admin


# ---- Seen eye ------------------------------------------------------------------------------------

def test_staff_sale_is_unseen_until_admin_ticks_it_and_staff_is_told(app, make_user):
    admin = team(make_user)
    rice = add_product(admin)
    kevin, boss = login(app, "kevin.n"), login(app, "jody.d")
    assert kevin.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)])).status_code == 302
    sale = Sale.query.one()
    assert SeenMark.query.count() == 0
    assert b'data-count="1"' in boss.get("/kigaliretail/sales/").data          # sidebar: 1 sale not seen yet

    res = boss.post(f"/kigaliretail/seen/sale/{sale.id}", data={"seen": "1"}, headers={"X-Requested-With": "fetch"})
    assert res.status_code == 200 and res.json["seen"] is True
    kevin_user = User.query.filter_by(username="kevin.n").one()
    note = Notification.query.filter_by(user_id=kevin_user.id, kind="seen").one()
    assert f"Jody has seen your order {sale.invoice_no}" in note.title

    res = boss.post(f"/kigaliretail/seen/sale/{sale.id}", data={"seen": "0"}, headers={"X-Requested-With": "fetch"})
    assert res.json["seen"] is False
    assert SeenMark.query.count() == 0 and Notification.query.filter_by(kind="seen").count() == 0


def test_only_admins_tick_and_admin_records_are_seen_at_once(app, make_user):
    admin = team(make_user)
    rice = add_product(admin)
    boss, aline = login(app, "jody.d"), login(app, "aline.u")
    boss.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    sale = Sale.query.one()
    assert SeenMark.query.filter_by(kind="sale", record_id=sale.id).count() == 1
    assert Notification.query.filter_by(kind="seen").count() == 0   # nobody to tell
    assert aline.post(f"/kigaliretail/seen/sale/{sale.id}", data={"seen": "0"}).status_code == 403
    assert boss.post("/kigaliretail/seen/nothing/1").status_code == 404


def test_finance_row_of_a_sale_uses_the_sales_eye(app, make_user):
    admin = team(make_user)
    rice = add_product(admin)
    login(app, "kevin.n").post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    from app.routes.business.seen.services import tx_key
    tx = Transaction.query.one()
    assert tx_key(tx) == ("sale", Sale.query.one().id)


# ---- Editing and deleting sales -------------------------------------------------------------------

def test_admin_edits_a_sale_stock_and_income_follow(client, make_user, sign_in):
    admin = make_user()
    rice = add_product(admin, qty=10)
    oil = add_product(admin, name="Cooking oil 20L", qty=5, price=51000)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 4, 46000)]))
    sale = Sale.query.one()
    res = client.post(f"/kigaliretail/sales/{sale.ref}/edit", data=sale_data([(rice.id, 10, 46000), (oil.id, 1, 50000)]))
    assert res.status_code == 302
    db.session.refresh(rice)
    db.session.refresh(oil)
    assert rice.quantity == 0 and oil.quantity == 4            # all 10 rice can be sold: the 4 already in the sale count
    sale = Sale.query.one()
    assert sale.total == 10 * 46000 + 50000 and sale.customer_name == "Walk-in customer" and len(sale.items) == 2
    assert StockMovement.query.filter_by(kind="sale").count() == 2
    tx = Transaction.query.one()
    assert tx.amount == sale.total


def test_editing_a_sale_cannot_oversell(client, make_user, sign_in):
    admin = make_user()
    rice = add_product(admin, qty=5)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 2, 46000)]))
    sale = Sale.query.one()
    res = client.post(f"/kigaliretail/sales/{sale.ref}/edit", data=sale_data([(rice.id, 6, 46000)]))
    assert res.status_code == 422 and b"Only 5 of Rice 50kg left" in res.data
    db.session.refresh(rice)
    assert rice.quantity == 3 and Sale.query.one().total == 2 * 46000   # nothing changed


def test_admin_deletes_a_sale(client, make_user, sign_in):
    admin = make_user()
    rice = add_product(admin, qty=10)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 3, 46000)]))
    sale = Sale.query.one()
    assert client.post(f"/kigaliretail/sales/{sale.ref}/delete").status_code == 302
    db.session.refresh(rice)
    assert rice.quantity == 10
    assert Sale.query.count() == 0 and Transaction.query.count() == 0 and StockMovement.query.count() == 0
    assert SeenMark.query.count() == 0
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    assert Sale.query.one().number == 2                          # numbers are never reused


def test_only_admins_edit_sales(app, make_user):
    admin = team(make_user)
    rice = add_product(admin)
    aline = login(app, "aline.u")
    aline.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    sale = Sale.query.one()
    assert aline.post(f"/kigaliretail/sales/{sale.ref}/edit", data=sale_data([(rice.id, 2, 46000)])).status_code == 403
    assert aline.post(f"/kigaliretail/sales/{sale.ref}/delete").status_code == 403
    assert b"data-sale-edit='" not in aline.get("/kigaliretail/sales/").data


# ---- Stock purchases, prices ----------------------------------------------------------------------

def edit_purchase(**overrides):
    data = {"quantity": "80", "unit_cost": "37000", "occurred_on": date.today().isoformat(), "note": "Corrected"}
    data.update(overrides)
    return {f"purchase-{k}": v for k, v in data.items()}


def test_admin_edits_and_deletes_a_purchase(client, make_user, sign_in):
    admin = make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())                     # 100 Rice 50kg at 38,000
    m = StockMovement.query.one()
    assert client.post(f"/kigaliretail/stock/purchases/{m.id}/edit", data=edit_purchase()).status_code == 302
    product = Product.query.one()
    assert product.quantity == 80 and product.unit_cost == 37000
    assert Transaction.query.one().amount == 80 * 37000

    rice = Product.query.one()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 70, 46000)]))   # 10 left
    res = client.post(f"/kigaliretail/stock/purchases/{m.id}/edit", data=edit_purchase(quantity="50"))
    assert res.status_code == 422 and b"can&#39;t go below 70" in res.data
    client.post(f"/kigaliretail/stock/purchases/{m.id}/delete")
    assert StockMovement.query.filter_by(kind="purchase").count() == 1   # refused: items were sold


def test_delete_unsold_purchase(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())
    p = Product.query.one()
    client.post("/kigaliretail/stock/buy", data=purchase(mode="refill", product_id=str(p.id), name="", quantity="20", unit_cost="40000"))
    last = StockMovement.query.order_by(StockMovement.id.desc()).first()
    assert client.post(f"/kigaliretail/stock/purchases/{last.id}/delete").status_code == 302
    db.session.refresh(p)
    assert p.quantity == 100 and p.unit_cost == 38000             # back to the earlier purchase's cost
    assert Transaction.query.count() == 1


def test_managers_buy_but_do_not_edit(app, make_user):
    team(make_user)
    aline = login(app, "aline.u")
    assert aline.post("/kigaliretail/stock/buy", data=purchase()).status_code == 302
    m, p = StockMovement.query.one(), Product.query.one()
    assert SeenMark.query.count() == 0                              # a manager's purchase waits for the boss
    assert aline.post(f"/kigaliretail/stock/purchases/{m.id}/edit", data=edit_purchase()).status_code == 403
    assert aline.post(f"/kigaliretail/stock/{p.ref}/price", data={"selling_price": "1"}).status_code == 403
    assert aline.post(f"/kigaliretail/stock/{p.ref}/minimum", data={"min_level": "1"}).status_code == 403


# ---- Finance ---------------------------------------------------------------------------------------

def test_edit_and_delete_manual_entry(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/finance/expense", data={"expense-amount": "85000", "expense-occurred_on": date.today().isoformat(),
                                          "expense-category": "Rent & utilities", "expense-party": "ISP",
                                          "expense-description": "Internet"})
    tx = Transaction.query.one()
    data = {"edit-amount": "90000", "edit-occurred_on": date.today().isoformat(), "edit-category": "Office supplies",
            "edit-party": "", "edit-description": "Printer paper"}
    assert client.post(f"/kigaliretail/finance/entries/{tx.id}/edit", data=data).status_code == 302
    tx = Transaction.query.one()
    assert tx.amount == 90000 and tx.category == "Office supplies" and tx.party is None
    res = client.post(f"/kigaliretail/finance/entries/{tx.id}/edit", data=dict(data, **{"edit-category": "Sales"}))  # an income category
    assert res.status_code == 422
    assert client.post(f"/kigaliretail/finance/entries/{tx.id}/delete").status_code == 302
    assert Transaction.query.count() == 0


def test_entries_from_other_pages_are_changed_there(client, make_user, sign_in):
    admin = make_user()
    rice = add_product(admin)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    tx = Transaction.query.one()
    client.post(f"/kigaliretail/finance/entries/{tx.id}/delete")
    assert Transaction.query.count() == 1


def test_fix_and_undo_salary_payment(client, make_user, sign_in):
    admin = make_user()
    e = Employee(business_id=admin.business_id, first_name="Marie", last_name="Uwera", job_title="Cashier", salary=350000)
    db.session.add(e)
    db.session.commit()
    sign_in()
    client.post("/kigaliretail/finance/salary", data={"employee_id": str(e.id), "period": date.today().strftime("%Y-%m"),
                                         "paid_on": date.today().isoformat(), "bonus": "0", "return_to": "finance"})
    p = SalaryPayment.query.one()
    res = client.post(f"/kigaliretail/finance/salaries/{p.id}/edit", data={"pay-paid_on": date.today().isoformat(), "pay-bonus": "25000"})
    assert res.status_code == 302
    p = SalaryPayment.query.one()
    assert p.basic == 350000 and p.net == 375000 and Transaction.query.one().amount == 375000
    assert client.post(f"/kigaliretail/finance/salaries/{p.id}/delete").status_code == 302
    assert SalaryPayment.query.count() == 0 and Transaction.query.count() == 0


# ---- Employees -------------------------------------------------------------------------------------

def employee_edit(**overrides):
    data = {"first_name": "Kevin", "last_name": "Ndayisaba", "email": "kevin@example.rw", "phone": "0788123456",
            "job_title": "Senior Cashier", "start_date": date.today().isoformat(), "salary": "400000", "access": "manager"}
    data.update(overrides)
    return {f"edit-{k}": v for k, v in data.items()}


def test_admin_edits_employee_and_login_follows(client, make_user, sign_in):
    admin = make_user()
    kevin = make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    e = Employee(business_id=admin.business_id, user_id=kevin.id, first_name="Kevin", last_name="N", job_title="Cashier", salary=1)
    db.session.add(e)
    db.session.commit()
    sign_in()
    assert client.post(f"/kigaliretail/employees/{e.id}/edit", data=employee_edit()).status_code == 302
    e, kevin = db.session.get(Employee, e.id), db.session.get(User, kevin.id)
    assert e.salary == 400000 and e.job_title == "Senior Cashier" and e.phone == "+250 788 123 456"
    assert kevin.full_name == "Kevin Ndayisaba" and kevin.role == Role.MANAGER and kevin.email == "kevin@example.rw"


def test_admin_cannot_change_own_access_and_managers_cannot_edit(app, client, make_user, sign_in):
    admin = make_user()
    me = Employee(business_id=admin.business_id, user_id=admin.id, first_name="Jody", last_name="D", job_title="Owner")
    db.session.add(me)
    db.session.commit()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    sign_in()
    res = client.post(f"/kigaliretail/employees/{me.id}/edit", data=employee_edit(first_name="Jody", last_name="D", access="staff"))
    assert res.status_code == 422 and b"own access level" in res.data
    assert login(app, "aline.u").post(f"/kigaliretail/employees/{me.id}/edit", data=employee_edit()).status_code == 403


# ---- Notifications ---------------------------------------------------------------------------------

def test_deleted_notification_stays_deleted(client, make_user, sign_in):
    admin = make_user()
    add_product(admin, name="Sugar 1kg", qty=2, min_level=10)
    sign_in()
    client.get("/kigaliretail/notifications/")
    note = Notification.query.one()
    assert client.post(f"/kigaliretail/notifications/{note.id}/delete").status_code == 302
    assert b"Sugar 1kg is running low" not in client.get("/kigaliretail/notifications/").data
    sync_alerts(admin.business_id)
    db.session.commit()
    assert Notification.query.count() == 1                         # not raised again


def test_delete_read_keeps_unread(client, make_user, sign_in):
    admin = make_user()
    for i, name in enumerate(["A", "B"]):
        db.session.add(Notification(business_id=admin.business_id, user_id=admin.id, key=f"k{i}", title=name,
                                    read_at=utcnow() if i == 0 else None))
    db.session.commit()
    sign_in()
    client.post("/kigaliretail/notifications/delete-read")
    assert [n.title for n in Notification.query.filter_by(deleted_at=None)] == ["B"]


def test_schema_upgrade_is_a_no_op_on_a_fresh_database(app):
    from app.utils.schema import add_missing_columns
    assert add_missing_columns() == []


def test_rename_an_item_from_its_purchase(client, make_user, sign_in):
    """Purchases › ⋮ › Rename item: the product's new name, the same SKU; a name another product has is refused."""
    from app.models import RecordEvent

    make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase())                        # Rice 50kg
    client.post("/kigaliretail/stock/buy", data=purchase(name="Beans 25kg"))
    rice = Product.query.filter_by(name="Rice 50kg").one()
    sku, move = rice.sku, StockMovement.query.filter_by(product_id=rice.id).first()
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert "Rename item" in page and 'id="renameModal"' in page
    res = client.post(f"/kigaliretail/stock/{rice.ref}/rename", data={"name": "Rice  Basmati 50kg", "purchase": str(move.id)})
    assert res.status_code == 302
    rice = db.session.get(Product, rice.id)
    assert rice.name == "Rice Basmati 50kg" and rice.sku == sku
    assert RecordEvent.query.filter_by(kind="purchase", record_id=move.id).count() == 1
    client.post(f"/kigaliretail/stock/{rice.ref}/rename", data={"name": "beans 25kg"})     # taken
    assert db.session.get(Product, rice.id).name == "Rice Basmati 50kg"


def test_a_products_description_is_viewed_and_changed_from_its_purchase(client, make_user, sign_in):
    """Purchases › ⋮ › Description: empty at first, written later (not when buying), changed or removed."""
    from app.models import RecordEvent

    make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(name="Beans 25kg"))
    beans = Product.query.filter_by(name="Beans 25kg").one()
    move = StockMovement.query.filter_by(product_id=beans.id).first()
    assert beans.description is None and 'id="descriptionModal"' in client.get("/kigaliretail/stock/").get_data(as_text=True)
    words = "Also called ibishyimbo in the north.\r\nSold in 25 kg bags."
    client.post(f"/kigaliretail/stock/{beans.ref}/description", data={"description": words, "purchase": str(move.id)})
    assert db.session.get(Product, beans.id).description == "Also called ibishyimbo in the north.\nSold in 25 kg bags."
    assert RecordEvent.query.filter_by(kind="purchase", record_id=move.id).count() == 1
    client.post(f"/kigaliretail/stock/{beans.ref}/description", data={"description": "  "})
    assert db.session.get(Product, beans.id).description is None                   # emptied: removed

    client.post("/firm/logout")
    sign_in(username="kevin.n")                                                    # staff may write the first one only
    client.post(f"/kigaliretail/stock/{beans.ref}/description", data={"description": "First words"})
    assert client.post(f"/kigaliretail/stock/{beans.ref}/description", data={"description": "x"}).status_code == 403


def test_an_items_history_and_description_from_the_stock_list(client, make_user, sign_in):
    """The stock list › ⋮: History of the SKU (in, out, moves, changes); Description: anyone writes the first one,
    only administrators change it."""
    from app.models import Location
    from tests.business.test_sales import sale_data

    make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(name="Beans 25kg"))
    beans = Product.query.filter_by(name="Beans 25kg").one()
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert "Your current stock" in page and 'data-filter="stockItems"' in page and "/products/" in page
    shelf = Location(business_id=beans.business_id, name="SH:A-01-01")
    db.session.add(shelf)
    db.session.commit()
    bulk = Location.query.filter_by(is_bulk=True).one()
    client.post("/kigaliretail/stock/move", data={"move-product_id": beans.id, "move-from_location": bulk.id,
                                                  "move-to_location": shelf.id, "move-quantity": "5"})
    client.post("/kigaliretail/sales/new", data=sale_data([(beans.id, 1, 50000)]))
    client.post(f"/kigaliretail/stock/{beans.ref}/rename", data={"name": "Beans 25 kg"})
    history = client.get(f"/kigaliretail/stock/products/{beans.ref}/history").get_data(as_text=True)
    for words in ("Purchase:", "P-INV-", "Moved 5 from Bulk H/W to SH:A-01-01", "Order: 1 out", "S-INV-", "Item changed", "Name"):
        assert words in history, words

    client.post("/firm/logout")
    sign_in(username="kevin.n")                                                    # staff: the first description only
    assert client.post(f"/kigaliretail/stock/{beans.ref}/description", data={"description": "Ibishyimbo"}).status_code == 302
    assert db.session.get(Product, beans.id).description == "Ibishyimbo"
    assert client.post(f"/kigaliretail/stock/{beans.ref}/description", data={"description": "x"}).status_code == 403
