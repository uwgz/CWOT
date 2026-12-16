"""Expenses paid ahead (Finance → Record expense → Covers N months): cash goes out the day it is paid, profit carries
each covered month its share — like equipment's depreciation (finance/depreciation.py prepaid)."""
from datetime import date

from app.extensions import db
from app.models import Transaction
from app.routes.business.finance.profit import profit_series, profit_summary
from app.routes.business.finance.services import record_money


def test_rent_for_january_to_april_paid_in_december(make_user):
    user = make_user()
    record_money(user, "expense", amount=160_000, category="Rent & utilities", description="January - April",
                 occurred_on=date(2026, 12, 9), covers_months=4, covers_from="2027-01")
    db.session.commit()
    tx = Transaction.query.one()
    assert (tx.useful_months, tx.covers_from) == (4, date(2027, 1, 1))
    bid = user.business_id
    assert profit_summary(bid, date(2026, 12, 1), date(2027, 1, 1))["running_total"] == 0
    assert profit_summary(bid, date(2027, 1, 1), date(2027, 2, 1))["running_total"] == 40_000
    months = [(date(2027, m, 1), date(2027, m + 1, 1)) for m in range(1, 6)]
    assert [s["running_total"] for s in profit_series(bid, months)] == [40_000, 40_000, 40_000, 40_000, 0]


def test_one_month_expenses_count_the_day_they_are_paid(make_user):
    user = make_user()
    record_money(user, "expense", amount=30_000, category="Rent & utilities", description="Electricity",
                 occurred_on=date(2026, 12, 9))
    db.session.commit()
    assert Transaction.query.one().useful_months is None
    assert profit_summary(user.business_id, date(2026, 12, 1), date(2027, 1, 1))["running_total"] == 30_000
