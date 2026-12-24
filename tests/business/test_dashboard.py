from datetime import date

from app.routes.business.dashboard.services import buckets, dashboard_data, date_range
from app.extensions import db
from app.models import Employee, Role, Transaction
from tests.business.test_sales import add_product, sale_data


def test_dashboard_shows_real_numbers(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=50, min_level=10)
    add_product(user, name="Sugar 1kg", qty=3, min_level=10, sku="SUGA0001")
    db.session.add(Employee(business_id=user.business_id, first_name="Marie", last_name="Uwera", job_title="Cashier", salary=300000))
    db.session.add(Transaction(business_id=user.business_id, kind="expense", category="Rent & utilities", description="Rent",
                               amount=200000, occurred_on=date.today()))
    db.session.commit()
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 2, 46000)]))

    d = dashboard_data(user.business_id)
    assert d["sales"] == 92000 and d["orders"] == 1
    assert d["income"] == 92000 and d["money_out"] == 200000 and d["net"] == -108000
    assert [p.name for p in d["low"]] == ["Sugar 1kg"]
    assert d["watch"][0].name == "Sugar 1kg"
    assert d["payroll"]["staff_count"] == 1 and d["payroll"]["remaining"] == 300000
    assert d["chart"]["sales"][-1] == 92000                       # the last 30 days: one point per day, today last
    assert sum(d["chart"]["span"]) == 30 and d["group"] == "day"  # every day, quiet ones squeezed together
    assert ("Rent & utilities", 200000) in d["out_categories"]
    # Profit: 92,000 sales − 76,000 cost of the 2 bags − 200,000 rent
    assert d["gross"] == 16000 and d["profit"] == -184000

    for days, group in ((15, "day"), (30, "day"), (90, "week"), (120, "week"), (180, "week"), (365, "month")):
        data = dashboard_data(user.business_id, days=days)
        start, end, prev_start, prev_end, *_ = date_range(days, date.today())
        assert (end - start).days == days and prev_end == start and (start - prev_start).days == days
        assert data["group"] == group and sum(data["chart"]["span"]) == len(buckets(group, start, end))
    everything = dashboard_data(user.business_id, days=0)           # all time: from the first thing recorded
    assert everything["sales"] == 92000 and everything["compare_text"] is None

    page = client.get("/kigaliretail/dashboard/")
    assert page.status_code == 200
    assert b"Money in vs money out by day" in page.data and b"Sugar 1kg" in page.data and b"Walk-in customer" in page.data
    for key, text in ((90, b"by week"), (365, b"by month"), (0, b"All time"), (7, b"by day")):
        res = client.post("/kigaliretail/dashboard/range", data={"range": key})
        assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/dashboard/")   # no ?range=
        assert text in client.get("/kigaliretail/dashboard/").data                  # kept for the sign-in
    client.post("/kigaliretail/dashboard/range", data={"range": 99})               # unknown: back to 7 days
    assert b"by day" in client.get("/kigaliretail/dashboard/").data


def test_managers_see_no_money(client, make_user, sign_in):
    make_user(username="mgr", role=Role.MANAGER)
    sign_in(username="mgr")
    page = client.get("/kigaliretail/dashboard/")
    assert page.status_code == 200
    assert b"Orders by day" in page.data
    assert b"Money in vs money out" not in page.data and b"Net cash flow" not in page.data and b"Profit" not in page.data
    assert b'"income": null' in page.data


def test_staff_cannot_open_dashboard(client, make_user, sign_in):
    make_user(username="staff", role=Role.STAFF)
    sign_in(username="staff")
    assert client.get("/kigaliretail/dashboard/").status_code == 403


def test_empty_business_dashboard(client, make_user, sign_in):
    make_user()
    sign_in()
    page = client.get("/kigaliretail/dashboard/")
    assert page.status_code == 200 and b"No orders yet" in page.data


def test_ranges_count_back_from_today():
    """7 days = today and the 6 days before it, compared with the 7 days before that."""
    start, end, prev_start, prev_end, label, vs = date_range(7, date(2026, 12, 2))
    assert (start, end, prev_start, prev_end) == (date(2026, 11, 26), date(2026, 12, 3), date(2026, 11, 19), date(2026, 11, 26))
    assert label == "Nov 26 – Dec 2, 2026" and vs == "vs previous 7 days"
    start, end, prev_start, prev_end, _, _ = date_range(30, date(2026, 12, 2))
    assert (start, prev_start) == (date(2026, 11, 3), date(2026, 10, 4))
    start, end, prev_start, prev_end, _, vs = date_range(0, date(2026, 12, 2), first=date(2026, 5, 14))
    assert (start, prev_start, prev_end, vs) == (date(2026, 5, 14), date(2026, 5, 14), date(2026, 5, 14), None)


def test_chart_leaves_off_the_last_empty_days(app, make_user):
    """Today with nothing yet isn't drawn as a drop to zero (a quiet day in the middle stays)."""
    user = make_user()
    for day in (1, 3):
        db.session.add(Transaction(business_id=user.business_id, kind="expense", category="Rent & utilities",
                                   description="Rent", amount=1000, occurred_on=date(2026, 11, day)))
    db.session.commit()
    labels = dashboard_data(user.business_id, days=0, today=date(2026, 11, 6))["chart"]["labels"]
    assert len(labels) == 3                   # Nov 1, the quiet Nov 2, Nov 3 — not Nov 4, 5 and 6
    assert len(dashboard_data(user.business_id, today=date(2026, 12, 2))["chart"]["labels"]) == 2   # at least 2


def test_chart_squeezes_quiet_stretches(app, make_user):
    """Two or more quiet days in a row become one grey point "Nov 2–8"; one quiet day stays as it is."""
    user = make_user()
    for day in (1, 9, 11):
        db.session.add(Transaction(business_id=user.business_id, kind="expense", category="Rent & utilities",
                                   description="Rent", amount=1000, occurred_on=date(2026, 11, day)))
    db.session.commit()
    chart = dashboard_data(user.business_id, days=0, today=date(2026, 11, 20))["chart"]
    assert chart["labels"] == ["Nov 1", "Nov 2–8", "Nov 9", "Nov 10", "Nov 11"]
    assert chart["span"] == [1, 7, 1, 1, 1] and chart["out"][1] == 0


def test_the_dashboard_greets_by_the_time_of_day(client, make_user, sign_in):
    from tests.test_api import API, api_sign_in, auth

    make_user()
    sign_in()
    for address in ("/kigaliretail/dashboard/", "/kigaliretail/stock/"):            # every page, not only the dashboard
        page = client.get(address).get_data(as_text=True)
        assert "Countwell.notice(" in page and "cw-greeted" in page
    got = client.get(API + "/me", headers=auth(api_sign_in(client))).get_json()["greeting"]
    assert got["icon"] in ("sun", "moon") and got["name"] and got["line"]
