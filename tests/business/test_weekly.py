"""Reports → Weekly: prepared by itself once Saturday is over, reviewed by administrators, emailed only to people of
the company."""
import json
from datetime import date, datetime, timedelta, timezone

from app.extensions import db
from app.models import Business, Partner, Role, Sale, StockMovement, User, WeeklyReport
from app.routes.business.reports import weekly
from app.routes.business.sales.services import record_sale
from tests.business.test_sales import add_product
from tests.test_api import api_sign_in, get
from tests.test_api_pages import post

PAGE = "/kigaliretail/reports/weekly/"


def _business():
    return Business.query.filter_by(username="kigaliretail").one()


def _a_week(make_user):
    """A business with last week's work: Jody (admin) and Eric (staff) took orders, Jody bought stock, a known
    customer still owes. Returns (admin, staff, (Sunday, Saturday))."""
    admin = make_user()
    eric = make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    business = _business()
    business.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    start, end = weekly.last_week(business)
    rice = add_product(admin, qty=100, price=46000, cost=38000)
    record_sale(admin, customer="Walk-in customer", sold_on=start + timedelta(days=1), notes="",
                lines=[{"product_id": rice.id, "quantity": 2, "unit_price": 46000}])
    record_sale(eric, customer="Walk-in customer", sold_on=end, notes="",
                lines=[{"product_id": rice.id, "quantity": 1, "unit_price": 46000}])
    hotel = Partner(business_id=business.id, name="Hotel Sample", phone="0788 000 000")
    db.session.add(hotel)
    db.session.flush()
    db.session.add(Sale(business_id=business.id, number=99, customer_name="Hotel Sample", partner_id=hotel.id,
                        sold_on=start - timedelta(days=10), total=50000, paid_amount=20000, created_by_id=admin.id))
    db.session.add(StockMovement(business_id=business.id, product_id=rice.id, kind="purchase", quantity=10,
                                 unit_cost=38000, total_cost=380000, occurred_on=start + timedelta(days=2),
                                 txn_no="P-INV-1", user_id=admin.id))
    db.session.add(StockMovement(business_id=business.id, product_id=rice.id, kind="purchase", quantity=5,
                                 unit_cost=38000, total_cost=190000, occurred_on=end + timedelta(days=1),   # next week
                                 txn_no="P-INV-2", user_id=admin.id))
    db.session.commit()
    return admin, eric, (start, end)


def test_the_week_ends_on_saturday():
    b = Business(timezone="Africa/Kigali")
    sunday = datetime(2026, 12, 20, 9, tzinfo=timezone.utc)
    assert weekly.last_week(b, sunday) == (date(2026, 12, 13), date(2026, 12, 19))
    saturday_noon = datetime(2026, 12, 19, 10, tzinfo=timezone.utc)                   # Saturday is not over yet
    assert weekly.last_week(b, saturday_noon) == (date(2026, 12, 6), date(2026, 12, 12))
    saturday_late = datetime(2026, 12, 19, 22, 30, tzinfo=timezone.utc)               # 00:30 Sunday in Kigali
    assert weekly.last_week(b, saturday_late)[1] == date(2026, 12, 19)
    assert weekly.week_label(date(2026, 12, 27), date(2027, 1, 2)) == "27 Dec 2026 – 2 Jan 2027"


def test_prepared_once_with_who_did_what_and_who_owes(make_user):
    admin, eric, (start, end) = _a_week(make_user)
    report = weekly.prepare_due(_business())
    db.session.commit()
    assert report is not None and weekly.prepare_due(_business()) is None          # once
    assert weekly.prepare_all() == 0
    n = report.numbers
    assert n["orders"]["count"] == 2 and n["orders"]["total"] == 3 * 46000
    assert n["purchases"] == {"count": 1, "total": 380000}                            # next week's isn't in
    people = {p["name"]: p for p in n["people"]}
    assert people["Jody D"]["orders"] == 1 and people["Jody D"]["order_total"] == 92000
    assert people["Jody D"]["profit"] == 92000 - 2 * 38000 and people["Jody D"]["purchases"] == 1
    assert people["Eric N"]["orders"] == 1 and people["Eric N"]["purchases"] == 0
    assert n["owing"] == [{"name": "Hotel Sample", "phone": "0788 000 000", "owed": 30000, "orders": 1,
                           "since": (start - timedelta(days=10)).isoformat()}]
    assert n["profit"]["gross"] == 3 * 46000 - 3 * 38000
    assert sum(d["orders"] for d in n["days"]) == 2 and len(n["days"]) == 7
    from app.models import Notification
    assert Notification.query.filter_by(user_id=admin.id, key=f"weekly:{report.code}").count() == 1
    assert Notification.query.filter_by(user_id=eric.id).count() == 0


def test_a_new_business_waits_for_its_first_whole_week(make_user):
    make_user()
    assert weekly.prepare_due(_business()) is None and WeeklyReport.query.count() == 0


def test_only_administrators_see_it_and_email_only_goes_to_the_company(client, make_user, sign_in, app):
    admin, eric, (start, end) = _a_week(make_user)
    outsider = make_user(business="Other Shop", username="zed.o", role=Role.STAFF, name="Zed O")
    report = weekly.prepare_due(_business())
    db.session.commit()
    sign_in()
    page = client.get(PAGE).get_data(as_text=True)
    assert "To review" in page and report.code in page
    view = client.get(PAGE + report.code).get_data(as_text=True)
    assert "Who did what" in view and "Hotel Sample" in view and "Eric N" in view
    assert "zed.o" not in view and "Zed O" not in view                              # nobody from elsewhere
    pdf = client.get(PAGE + report.code + "/pdf")
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"

    outbox = app.extensions.setdefault("mail_outbox", [])
    before = len(outbox)
    client.post(PAGE + report.code + "/share", data={"people": [str(outsider.id)]})  # not of this company
    assert len(outbox) == before and db.session.get(WeeklyReport, report.id).shared_with is None
    client.post(PAGE + report.code + "/share", data={"people": [str(eric.id)]})
    sent = outbox[before:]
    assert [m["to"] for m in sent] == [eric.email] and sent[0]["attachments"][0].endswith(".pdf")
    done = db.session.get(WeeklyReport, report.id)
    assert done.reviewed_at is not None and json.loads(done.shared_with)[0]["user_id"] == eric.id
    client.post(PAGE + report.code + "/again")                                     # emailed: stays as it was sent
    assert db.session.get(WeeklyReport, report.id).data == done.data

    client.post("/firm/logout")
    sign_in(username="eric.n")
    assert client.get(PAGE).status_code == 403 and client.get(PAGE + report.code).status_code == 403
    assert "reports/weekly" not in client.get("/kigaliretail/reports/punch/").get_data(as_text=True)


def test_reviewed_and_prepared_again(client, make_user, sign_in):
    admin, eric, (start, end) = _a_week(make_user)
    report = weekly.prepare_due(_business())
    db.session.commit()
    sign_in()
    client.post(PAGE + report.code + "/reviewed")
    assert db.session.get(WeeklyReport, report.id).reviewed_by_name == "Jody D"
    rice = add_product(admin, name="Beans 25kg", qty=10, price=30000, cost=20000)
    record_sale(admin, customer="Walk-in customer", sold_on=end, notes="",                 # entered late
                lines=[{"product_id": rice.id, "quantity": 1, "unit_price": 30000}])
    db.session.commit()
    client.post(PAGE + report.code + "/again")
    assert db.session.get(WeeklyReport, report.id).numbers["orders"]["count"] == 3


def test_the_windows_app(client, make_user):
    admin, eric, (start, end) = _a_week(make_user)
    report = weekly.prepare_due(_business())
    db.session.commit()
    token = api_sign_in(client)
    listed = get(client, "/weekly", token).get_json()
    assert listed["reports"][0]["code"] == report.code and listed["reports"][0]["orders"] == 138000
    one = get(client, f"/weekly/{report.code}", token).get_json()
    assert one["orders"]["count"] == 2 and one["owing_total"] == 30000
    assert {p["name"] for p in one["people_to_email"]} == {"Jody D", "Eric N"}
    res = post(client, f"/web/reports/weekly/{report.code}/share", token, {"people": [eric.id]}).get_json()
    assert res["ok"], res
    assert get(client, f"/weekly/{report.code}", token).get_json()["sent"][0]["email"] == eric.email
