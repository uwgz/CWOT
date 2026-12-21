"""Reports → Financial goal (reports/goal.py): administrators set it; the plan cuts only running costs
with room (never salaries, taxes, insurance, loan interest or marketing) and turns the rest into sales or prices."""
from datetime import date, timedelta

import pytest

from app.extensions import db
from app.models import Business, BusinessGoal, Role, Transaction
from app.routes.business.reports import goal as goals
from app.utils.timezones import business_today

DASH = "/kigaliretail/dashboard/"
GOAL = "/kigaliretail/reports/goal"


def _month_starts(today, n=3):
    out, y, m = [], today.year, today.month
    for _ in range(n):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        out.append(date(y, m, 10))
    return out


def _three_months(bid, today):
    for day in _month_starts(today):
        for kind, cat, amount in (("income", "Service fees", 1_000_000), ("expense", "Office supplies", 200_000),
                                  ("expense", "Rent & utilities", 300_000), ("expense", "Marketing", 100_000)):
            db.session.add(Transaction(business_id=bid, kind=kind, category=cat, description=cat, amount=amount, occurred_on=day))
    db.session.commit()


def test_admin_sets_a_goal_and_sees_the_plan(client, make_user, sign_in):
    user = make_user()
    biz = Business.query.get(user.business_id)
    today = business_today(biz)
    _three_months(biz.id, today)
    sign_in()
    page = client.get(DASH).get_data(as_text=True)
    assert "Financial goal" in page and "Set a goal" in page and "goalModal" not in page   # set in Reports
    page = client.get(GOAL + "/").get_data(as_text=True)
    assert "Set a goal" in page and "goalModal" in page

    when = today + timedelta(days=365)
    res = client.post(GOAL, data={"amount": "10,000,000", "target_date": when.isoformat()})
    assert res.status_code == 302
    g = BusinessGoal.query.one()
    assert g.amount == 10_000_000 and g.target_date == when and g.started_on == today

    p = goals.plan(biz)
    assert p.months_counted == 3 and p.pace == pytest.approx(400_000)       # 1,000,000 − 600,000 a month
    assert p.status == "income"
    cut = {x.name: x.cut for x in p.cuts}
    assert cut == {"Office supplies": pytest.approx(60_000), "Rent & utilities": pytest.approx(30_000)}
    assert "Marketing" not in cut                                            # it brings the sales
    assert p.extra_income == pytest.approx(p.needed - 400_000 - 90_000)
    assert p.extra_sales is None and p.price_rise is None                   # no sales recorded: nothing to scale
    page = client.get(DASH).get_data(as_text=True)
    assert "Needs more sales" in page and "See the full plan" in page and "Office supplies" not in page
    page = client.get(GOAL + "/").get_data(as_text=True)
    for text in ("Needs more sales", "Office supplies", "Record your sales", "Your average month", "Month by month",
                 "The last months", "How the plan works", "Kept as they are"):
        assert text in page, text
    assert client.get("/kigaliretail/dashboard/goal", follow_redirects=False).status_code in (404, 405)


def test_more_sales_and_price_rise_follow_the_margin(app, make_user, monkeypatch):
    user = make_user()
    biz = Business.query.get(user.business_id)
    today = business_today(biz)
    db.session.add(BusinessGoal(business_id=biz.id, amount=1_200_000, target_date=today + timedelta(days=366), started_on=today))
    db.session.commit()
    month = {"sales": 1_000_000, "gross": 250_000, "other": 0, "running": [("Rent & utilities", 100_000)],
             "salaries": 100_000, "net": 50_000, "margin": 0.25}
    monkeypatch.setattr(goals, "monthly", lambda bid, t: (month, 3))
    p = goals.plan(biz)
    assert p.pace == pytest.approx(50_000) and [x.name for x in p.cuts] == ["Rent & utilities"]
    assert p.extra_income == pytest.approx(p.needed - 50_000 - 10_000)
    assert p.extra_sales == pytest.approx(p.extra_income / 0.25)            # profit ÷ gross margin
    assert p.price_rise == pytest.approx(p.extra_income / 1_000_000)
    assert "Salaries" in [x.name for x in p.lines if x.kind == "need"]


def test_dates_and_amounts_are_checked(client, make_user, sign_in):
    user = make_user()
    today = business_today(Business.query.get(user.business_id))
    sign_in()
    client.post(GOAL, data={"amount": "500000", "target_date": (today + timedelta(days=5)).isoformat()})
    client.post(GOAL, data={"amount": "0", "target_date": (today + timedelta(days=90)).isoformat()})
    client.post(GOAL, data={"amount": "abc", "target_date": (today + timedelta(days=90)).isoformat()})
    assert BusinessGoal.query.count() == 0
    client.post(GOAL, data={"amount": "500000", "target_date": (today + timedelta(days=90)).isoformat()})
    client.post(GOAL, data={"amount": "800000", "target_date": (today + timedelta(days=120)).isoformat()})
    assert BusinessGoal.query.count() == 1 and BusinessGoal.query.one().amount == 800_000   # changed, not doubled


def test_reached_and_removed(client, make_user, sign_in):
    user = make_user()
    biz = Business.query.get(user.business_id)
    today = business_today(biz)
    sign_in()
    client.post(GOAL, data={"amount": "1000", "target_date": (today + timedelta(days=60)).isoformat()})
    db.session.add(Transaction(business_id=biz.id, kind="income", category="Service fees", description="Fee", amount=5000, occurred_on=today))
    db.session.commit()
    assert goals.plan(biz).status == "reached"
    assert "Mark as reached" in client.get(GOAL + "/").get_data(as_text=True)
    client.post(GOAL + "/end", data={"action": "done"})
    assert BusinessGoal.query.one().completed_on == today and goals.active(biz.id) is None

    client.post(GOAL, data={"amount": "9000", "target_date": (today + timedelta(days=60)).isoformat()})
    client.post(GOAL + "/end", data={"action": "remove"})
    assert BusinessGoal.query.count() == 1                                   # only the reached one is kept


def test_only_administrators(client, make_user, sign_in):
    make_user()
    make_user(username="mike.m", role=Role.MANAGER, name="Mike M")
    sign_in(username="mike.m")
    assert "Financial goal" not in client.get(DASH).get_data(as_text=True)
    assert "Financial goal" not in client.get("/kigaliretail/reports/").get_data(as_text=True)
    assert client.get(GOAL + "/").status_code in (302, 403)
    res = client.post(GOAL, data={"amount": "1000", "target_date": (date.today() + timedelta(days=60)).isoformat()})
    assert res.status_code in (302, 403) and BusinessGoal.query.count() == 0


def test_checkpoints_follow_a_straight_line(app, make_user):
    user = make_user()
    biz = Business.query.get(user.business_id)
    today = business_today(biz)
    g = BusinessGoal(business_id=biz.id, amount=1_200_000, target_date=today + timedelta(days=365), started_on=today)
    db.session.add(g)
    db.session.commit()
    rows = goals.checkpoints(biz.id, g, today)
    assert rows[0]["current"] and rows[0]["made"] == 0 and rows[0]["total"] == 0
    assert [r["made"] for r in rows[1:]] == [None] * (len(rows) - 1) and len(rows) == 1 + goals.CHECKPOINTS_AHEAD
    assert all(a["on_plan"] < b["on_plan"] for a, b in zip(rows, rows[1:]))
    assert len(goals.recent(biz.id, today)) == 4 and goals.recent(biz.id, today)[-1]["partial"]
