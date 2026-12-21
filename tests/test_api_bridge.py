"""The desktop app runs the website's own forms (app/routes/api/bridge.py), and its messages and notifications."""
from datetime import date
from io import BytesIO

from flask import g
from PIL import Image

from app.extensions import db
from app.models import Message, Notification, Product, Role, Sale, SeenMark, Transaction, User
from app.models.business.stock import BULK_LOCATION
from tests.business.test_locations import loc_id, place, where
from tests.business.test_sales import add_product
from tests.test_api import API, api_sign_in, auth, get
from tests.test_api_pages import post


def test_move_stock_and_set_a_price_with_the_websites_forms(client, make_user):
    user = make_user()
    oil = place(add_product(user, name="Coconut oil 1L", qty=0), **{BULK_LOCATION: 100, "A": 5})
    token = api_sign_in(client)
    bid = user.business_id
    res = post(client, "/web/stock/move", token, {"move-product_id": oil.id, "move-from_location": loc_id(bid, BULK_LOCATION),
                                                  "move-to_location": loc_id(bid, "A"), "move-quantity": 60})
    body = res.get_json()
    assert res.status_code == 200 and body["ok"] is True, body
    assert any("Refilled A: 60" in m["text"] for m in body["messages"])
    assert where(oil) == {BULK_LOCATION: 40, "A": 65}

    res = post(client, "/web/stock/move", token, {"move-product_id": oil.id, "move-from_location": loc_id(bid, "A"),
                                                  "move-to_location": loc_id(bid, BULK_LOCATION), "move-quantity": 999})
    body = res.get_json()
    assert res.status_code == 422 and body["ok"] is False and "A only has 65" in body["errors"]["quantity"]

    res = post(client, f"/web/stock/{oil.ref}/price", token, {"selling_price": "5500"})
    assert res.get_json()["ok"] and db.session.get(Product, oil.id).selling_price == 5500


def test_edit_and_delete_a_sale_and_the_seen_eye(client, make_user):
    user = make_user()
    rice = add_product(user)
    token = api_sign_in(client)
    post(client, "/sales", token, {"customer": "Jean Habimana", "date": date.today().isoformat(), "notes": "Cash",
                                   "payment": "paid", "lines": [{"product_id": rice.id, "quantity": 1, "unit_price": 46000}]})
    sale = Sale.query.one()
    detail = get(client, f"/sales/{sale.ref}", token).get_json()
    assert detail["lines"] == [{"product_id": rice.id, "name": "Rice 50kg", "quantity": 1, "unit_price": 46000}]
    res = post(client, f"/web/sales/{sale.ref}/edit", token, {
        "customer": "Jean Habimana", "sold_on": date.today().isoformat(), "notes": "Cash", "payment": "paid",
        "item_product": [rice.id], "item_qty": [3], "item_price": [46000]})
    assert res.get_json()["ok"], res.get_json()
    assert db.session.get(Sale, sale.id).total == 138000

    g.pop("_login_user", None)
    res = client.post(f"{API}/web/seen/sale/{sale.id}", headers={**auth(token), "X-Requested-With": "fetch"}, json={"seen": "1"})
    assert res.get_json()["json"]["seen"] is True and SeenMark.query.count() == 1

    res = post(client, f"/web/sales/{sale.ref}/delete", token, {})
    assert res.get_json()["ok"] and Sale.query.count() == 0


def test_only_the_desktop_pages_can_be_reached(client, make_user):
    make_user()
    token = api_sign_in(client)
    assert post(client, "/web/employees/new", token, {}).status_code != 404        # Employees: in the app too
    assert post(client, "/web/settings/", token, {}).status_code == 404
    assert post(client, "/web/finance/cash", token, {"cash_on_hand": "1"}).status_code != 404   # the cash position: in the app
    g.pop("_login_user", None)
    assert client.post(f"{API}/web/stock/move", json={}).status_code == 401       # never without the token


def test_a_staff_member_gets_the_websites_answer_for_admin_pages(client, make_user):
    user = make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    oil = add_product(user)
    token = api_sign_in(client, "kevin.n")
    res = post(client, f"/web/stock/{oil.ref}/price", token, {"selling_price": "1"})
    assert res.status_code == 403 and res.get_json()["ok"] is False


def test_finance_entry_edit_and_delete(client, make_user):
    make_user()
    token = api_sign_in(client)
    post(client, "/finance/expense", token, {"amount": 15000, "date": date.today().isoformat(),
                                            "category": "Transport & fuel", "description": "Moto"})
    tx = Transaction.query.one()
    res = post(client, f"/web/finance/entries/{tx.id}/edit", token, {
        "edit-amount": "20000", "edit-occurred_on": date.today().isoformat(), "edit-category": "Transport & fuel",
        "edit-description": "Moto to the market", "edit-party": ""})
    assert res.get_json()["ok"], res.get_json()
    assert db.session.get(Transaction, tx.id).amount == 20000
    data = get(client, "/finance", token).get_json()
    assert data["transactions"][0]["edit"] is True and data["transactions"][0]["seen_kind"] == "transaction"
    assert post(client, f"/web/finance/entries/{tx.id}/delete", token, {}).get_json()["ok"]
    assert Transaction.query.count() == 0


def test_profile_photo_upload(client, make_user):
    make_user()
    token = api_sign_in(client)
    img = BytesIO()
    Image.new("RGB", (300, 300), (200, 30, 30)).save(img, "JPEG")
    img.seek(0)
    g.pop("_login_user", None)
    res = client.post(f"{API}/web/account/photo", headers=auth(token), data={"photo": (img, "me.jpg")},
                      content_type="multipart/form-data")
    assert res.get_json()["ok"], res.get_json()
    assert User.query.one().photo_version == 1
    assert get(client, "/photo", token).status_code == 200


def test_messages_and_notifications(client, make_user):
    make_user()
    marie = make_user(username="marie.u", name="Marie U")
    token = api_sign_in(client)
    convos = get(client, "/messages", token).get_json()["conversations"]
    assert convos[0]["everyone"] is True
    code = next(c["code"] for c in convos if c["name"] == "Marie U")
    res = post(client, f"/messages/{code}", token, {"body": "Do we have cement?"})
    assert res.status_code == 200 and res.get_json()["message"]["mine"] is True
    msg = Message.query.one()
    assert msg.recipient_id == marie.id
    thread = get(client, f"/messages/{code}", token).get_json()
    assert thread["title"] == "Marie U" and thread["messages"][0]["body"] == "Do we have cement?"
    assert thread["messages"][0]["delete_until"] is not None
    assert post(client, f"/messages/{code}/delete", token, {"id": msg.id}).get_json()["ok"]
    assert db.session.get(Message, msg.id).deleted_at is not None

    user = User.query.filter_by(username="jody.d").one()
    db.session.add(Notification(business_id=user.business_id, user_id=user.id, kind="stock", key="t1",
                                title="Move 10 rice", link="/firm/stock/"))
    db.session.commit()
    items = get(client, "/notifications", token).get_json()["items"]
    note = next(i for i in items if i["title"] == "Move 10 rice")
    assert note["page"] == "stock" and note["read"] is False
    assert post(client, f"/notifications/{note['id']}/read", token, {}).get_json()["ok"]
    assert post(client, "/notifications/read-all", token, {}).get_json()["ok"]
    assert post(client, f"/notifications/{note['id']}/delete", token, {}).get_json()["ok"]


def test_the_forms_csrf_check_is_passed_with_the_token(app, client, make_user):
    """With CSRF on (as on the real website), the bridge's own form token is accepted — and a cookie is never needed."""
    user = make_user()
    oil = add_product(user)
    token = api_sign_in(client)
    app.config["WTF_CSRF_ENABLED"] = True
    res = post(client, f"/web/stock/{oil.ref}/minimum", token, {"min_level": "7"})
    assert res.get_json()["ok"], res.get_json()
    assert db.session.get(Product, oil.id).min_level == 7


def test_notes_for_a_page_and_the_numbers_behind_the_loss_card(client, make_user):
    make_user()
    token = api_sign_in(client)
    body = get(client, "/guide/profit", token).get_json()
    assert body["title"] == "Profit & loss" and body["terms"]
    assert any('class="math"' in f for t in body["terms"] for f in t["formula"])
    assert "<script" not in str(body)
    assert get(client, "/guide/profit?lang=fr", token).status_code == 200
    assert get(client, "/guide/nothing-here", token).status_code == 404

    cap = get(client, "/finance", token).get_json()["capacity"]
    assert {"avg_cash_in", "avg_cash_out", "months_measured", "stock_value"} <= set(cap)


def test_location_labels_come_as_a_pdf_and_a_refusal_as_a_message(client, make_user):
    user = make_user()
    place(add_product(user, name="Coconut oil 1L", qty=0), **{BULK_LOCATION: 10, "A": 5})
    token = api_sign_in(client)
    res = get(client, "/web/stock/locations/labels.pdf?w=60&h=12&margin=10&gap=2&paper=A4", token)
    assert res.status_code == 200 and res.data[:4] == b"%PDF"
    res = get(client, "/web/stock/locations/labels.pdf?w=200&h=100&margin=30&gap=0&paper=A5", token)
    assert res.status_code == 422 and "doesn't fit" in res.get_json()["message"]


def test_rentals_and_cash_position_in_the_app(client, make_user):
    from app.models import FinanceSettings, RentalItem

    make_user()
    token = api_sign_in(client)
    res = post(client, "/web/stock/rentals", token, {"item-name": "Plastic chairs", "item-quantity": 50, "item-rate": 500,
                                                     "item-rate_unit": "day", "item-cost": 0,
                                                     "item-acquired_on": date.today().isoformat(), "item-note": "White"})
    assert res.get_json()["ok"], res.get_json()
    item = RentalItem.query.one()
    rentals = get(client, "/stock", token).get_json()["rentals"]
    assert rentals[0]["id"] == item.id and rentals[0]["rate_unit"] == "day" and rentals[0]["note"] == "White"
    assert post(client, f"/web/stock/rentals/{item.id}/active", token, {}).get_json()["ok"]
    assert db.session.get(RentalItem, item.id).is_active is False
    res = post(client, "/web/stock/rentals", token, {"item-name": "", "item-quantity": 1, "item-rate": 1,
                                                     "item-rate_unit": "day", "item-acquired_on": date.today().isoformat(),
                                                     "item-note": "x"})
    assert res.status_code == 422 and "name" in res.get_json()["errors"]
    assert post(client, f"/web/stock/rentals/{item.id}/delete", token, {}).get_json()["ok"]

    res = post(client, "/web/finance/cash", token, {"cash_on_hand": 5000000, "debts": 400000, "reserve_months": 3,
                                                    "target_months": 6})
    assert res.get_json()["ok"] and FinanceSettings.query.one().target_months == 6
    cap = get(client, "/finance", token).get_json()["capacity"]
    assert cap["configured"] and cap["target_months"] == 6 and cap["debts_counted"] == 400000


def test_employees_and_org_chart_in_the_app(client, make_user):
    from app.models import Employee, Partner

    make_user()
    token = api_sign_in(client)
    res = post(client, "/web/employees/new", token, {"first_name": "Marie", "last_name": "Uwera", "email": "marie@example.com",
                                                     "phone": "", "job_title": "Cashier", "start_date": date.today().isoformat(),
                                                     "salary": 300000, "access": Role.STAFF})
    body = res.get_json()
    assert body["ok"], body
    assert body["credentials"]["username"] == "marie.uwera" and body["credentials"]["password"]
    marie = Employee.query.filter_by(first_name="Marie").one()

    page = get(client, "/employees", token).get_json()
    row = next(p for p in page["people"] if p["name"] == "Marie Uwera")
    assert row["display_status"] == "Invited" and row["can"]["manage"] and page["kpis"]["headcount"] == 1

    assert post(client, f"/web/employees/{marie.ref}/status", token, {"status": "inactive"}).get_json()["ok"]
    assert post(client, f"/web/employees/{marie.ref}/username", token, {"username": "marie"}).get_json()["ok"]
    res = post(client, f"/web/employees/{marie.ref}/reset-password", token, {})
    assert res.get_json()["credentials"]["username"] == "marie"
    res = post(client, f"/web/employees/{marie.ref}/edit", token, {
        "edit-first_name": "Marie", "edit-last_name": "Uwera", "edit-email": "marie@example.com", "edit-phone": "",
        "edit-job_title": "Head cashier", "edit-start_date": date.today().isoformat(), "edit-salary": 350000,
        "edit-access": Role.STAFF})
    assert res.get_json()["ok"], res.get_json()

    assert post(client, "/web/partners/save", token, {"name": "Nyabugogo Wholesalers",
                                                               "note": "Orders on Mondays"}).get_json()["ok"]
    assert get(client, "/partners", token).get_json()["partners"][0]["name"] == "Nyabugogo Wholesalers"
    org = get(client, "/org", token).get_json()
    assert "partners" not in org and org["roots"] == [marie.id]                       # customers aren't on the chart
    partner = Partner.query.one()
    assert post(client, f"/web/partners/{partner.id}/delete", token, {}).get_json()["ok"]

    assert post(client, f"/web/employees/{marie.ref}/delete", token, {}).get_json()["ok"]
    assert Employee.query.count() == 0


def test_staff_cant_open_employees(client, make_user):
    make_user()
    make_user(username="sam.s", role=Role.STAFF, name="Sam S")
    token = api_sign_in(client, username="sam.s")
    assert get(client, "/employees", token).status_code == 403
    assert get(client, "/org", token).status_code == 200


def test_the_desktop_buttons_work_with_one_device_at_a_time(app, client, make_user):
    """With one device at a time on (as in real use), and two branches: the website pages the desktop app runs (seen
    eye, delete, photo …) act — they used to "sign out" the person, or send them to choose a branch, and do nothing. Signing in on the website then really signs the app out
    (401: it goes back to Sign in)."""
    from tests.business.test_branch_access import B
    from tests.conftest import PASSWORD, code_address, take_code

    from tests.business.test_branch_access import with_branch

    app.config["ONE_DEVICE"] = True
    user, _nyamata = with_branch(make_user)       # two branches: the website would ask which one first — not the app
    rice = add_product(user)
    token = api_sign_in(client)
    post(client, "/sales", token, {"customer": "Jean Habimana", "date": date.today().isoformat(), "notes": "Cash",
                                   "payment": "paid", "lines": [{"product_id": rice.id, "quantity": 1, "unit_price": 46000}]})
    sale = Sale.query.one()
    g.pop("_login_user", None)
    res = client.post(f"{API}/web/seen/sale/{sale.id}", headers={**auth(token), "X-Requested-With": "fetch"}, json={"seen": "1"})
    assert res.status_code == 200 and res.get_json()["json"]["seen"] is True and SeenMark.query.count() == 1
    g.pop("_login_user", None)
    res = post(client, f"/web/sales/{sale.ref}/delete", token, {})
    body = res.get_json()
    assert body["ok"] and Sale.query.count() == 0, body
    assert not any("another device" in m["text"] for m in body["messages"])

    browser = app.test_client()                                               # now the website, elsewhere
    browser.post("/firm/login", data={"business": "kigaliretail"})
    browser.post(B + "/login/", data={"username": "jody.d", "password": PASSWORD})
    browser.post(code_address("/firm"), data={"code": take_code()})
    g.pop("_login_user", None)
    assert get(client, "/me", token).status_code == 401                       # the app is signed out: back to Sign in
