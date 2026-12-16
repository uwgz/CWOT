"""Property (Stock › Property: business equipment, rental property) is spread over its useful life in profit
(straight-line) by depreciation entries in Finance: one per property per month, written once the month is over (kind
"deprec", DEP-…). Cash still leaves on the day it is paid; depreciation moves no money."""
from datetime import date, timedelta

from app.extensions import db
from app.models import RentalItem, Transaction
from app.routes.business.finance.depreciation import equipment, in_period, monthly_shares, post_all
from app.routes.business.finance.profit import profit_summary
from app.routes.business.reports.data import profit_sections
from tests.business.test_finance import money

STOCK = "/kigaliretail/stock/"


def months_ago(n):
    """The first day of the month n months before this one."""
    d = date.today().replace(day=1)
    for _ in range(n):
        d = (d - timedelta(days=1)).replace(day=1)
    return d


def gear(**overrides):
    data = {"kind": "equipment", "name": "Motorbike", "quantity": "1", "rate": "", "rate_unit": "day", "cost": "1800000",
            "acquired_on": months_ago(2).isoformat(), "useful_years": "3", "note": "For deliveries"}
    data.update(overrides)
    return {f"item-{k}": v for k, v in data.items() if v is not None}


def entries():
    return Transaction.query.filter_by(kind="deprec").order_by(Transaction.occurred_on).all()


def test_the_months_share_the_cost_exactly():
    assert monthly_shares(100, 3) == [33, 33, 34] and sum(monthly_shares(1_800_000, 36)) == 1_800_000
    bought = date(2026, 11, 15)
    assert in_period(3_600_000, 36, bought, date(2026, 11, 1), date(2026, 12, 1)) == 100_000      # its first month
    assert in_period(3_600_000, 36, bought, date(2026, 10, 1), date(2026, 11, 1)) == 0            # before it was bought
    assert in_period(3_600_000, 36, bought, None, date(2030, 1, 1)) == 3_600_000                  # never more than it cost


def test_one_entry_a_month_once_the_month_is_over(app, client, make_user, sign_in):
    user = make_user()
    sign_in()
    assert client.post(STOCK + "rentals", data=gear()).status_code == 302
    item = RentalItem.query.one()
    buy = Transaction.query.filter_by(kind="property").one()
    assert (buy.category, buy.amount, buy.useful_months, buy.source_id) == ("Equipment", 1_800_000, 36, item.id)
    written = entries()                                     # bought 2 months ago: those 2 months, not this one yet
    assert [(e.amount, e.source, e.source_id) for e in written] == [(50_000, "depreciation", buy.id)] * 2
    assert written[0].occurred_on == months_ago(1) - timedelta(days=1)            # the last day of its month
    assert written[0].txn_no.startswith("DEP-") and "month 1 of 36" in written[0].description
    assert post_all() == 0                                  # the daily run adds nothing twice
    s = profit_summary(user.business_id, months_ago(2), months_ago(1))
    assert dict(s["running"]) == {"Depreciation of equipment": 50_000} and s["net"] == -50_000
    assert profit_summary(user.business_id, months_ago(0), None)["running"] == []      # this month: not over yet
    one = equipment(user.business_id)[0]
    assert (one.to_date, one.book_value) == (100_000, 1_700_000)
    assert profit_sections(user.business_id, months_ago(2), months_ago(0))[-1].title == "Equipment and depreciation"
    from app.routes.business.finance.page import FinancePage
    from tests.business.test_page_classes import signed_in_as

    with signed_in_as(app, user):
        page = FinancePage(user, period="all")
        assert page.totals["expense"]["amount"] == 0 and page.totals["property"] == {"amount": 1_800_000, "count": 1}
        assert page.net_cash_flow == -1_800_000                          # depreciation moves no money
        assert page.count_by_kind["depreciation"] == 2 and page.count_by_kind["all"] == 1
        assert [t.kind for t in page.listed_transactions] == ["property"]                # on their own tab
        assert len(FinancePage(user, period="all", kind="depreciation").listed_transactions) == 2
    shown = client.get("/kigaliretail/finance/?period=all&kind=depreciation").get_data(as_text=True)
    assert "Depreciation" in shown and "month 2 of 36" in shown
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert "Business equipment" in page and "1,700,000" in page             # value now: cost − the entries


def test_the_daily_run_writes_the_month_just_over(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(STOCK + "rentals", data=gear())
    db.session.query(Transaction).filter_by(kind="deprec").delete()
    db.session.commit()
    assert post_all() == 2 and len(entries()) == 2


def test_equipment_can_t_be_typed_as_an_expense(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/finance/expense", data=money("expense", amount="360000", category="Equipment"))
    assert res.status_code == 422 and Transaction.query.count() == 0


def test_without_a_life_it_is_36_months(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(STOCK + "rentals", data=gear(cost="360000", useful_years=None))
    assert [e.amount for e in entries()] == [10_000, 10_000]


def test_changing_equipment_writes_its_entries_again(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(STOCK + "rentals", data=gear())
    item = RentalItem.query.one()
    client.post(STOCK + "rentals", data=gear(item_id=str(item.id), name="Motorbike TVS", cost="2400000", useful_years="4"))
    tx = Transaction.query.filter_by(kind="property").one()
    assert (tx.amount, tx.useful_months, tx.kind) == (2_400_000, 48, "property") and "Motorbike TVS" in tx.description
    assert [e.amount for e in entries()] == [50_000, 50_000] and "month 1 of 48" in entries()[0].description
    client.post(STOCK + f"rentals/{item.id}/delete")
    assert RentalItem.query.count() == 0 and Transaction.query.count() == 0
