"""The goal plan (app/utils/goal_plan.py): what to put aside a month, wants cut before needs (never essentials),
then the income still missing; worked out by hand."""
from datetime import date

import pytest

from app.utils.goal_plan import Line, deadline_error, make

TODAY = date(2026, 1, 1)
YEAR = date(2027, 1, 1)                  # 365 days: 11.99 months


def lines():
    return [Line("Rent", 400, "need"), Line("Food & Dining", 200, "want", 0.5), Line("Entertainment", 100, "want", 0.5),
            Line("Groceries", 300, "trim", 0.1)]


def test_on_track():
    p = make(TODAY, YEAR, target=6000, progress=0, income=2000, lines=lines())       # spends 1,000: puts aside 1,000
    assert p.status == "on_track" and p.needed == pytest.approx(6000 / (365 / 30.44)) and not p.cuts
    assert p.pace == 1000 and p.gap < 0


def test_wants_first_the_biggest_first_then_trims_never_needs():
    # needs 1,300 a month (15,600 over ~12 months); puts aside 1,000: 300 missing → Food 100 + Entertainment 50 = 150,
    # then Groceries 30 = 180; still 120 missing → more income
    p = make(TODAY, YEAR, target=1300 * 365 / 30.44, progress=0, income=2000, lines=lines())
    assert p.gap == pytest.approx(300)
    assert [(x.name, x.cut) for x in p.cuts] == [("Food & Dining", 100), ("Entertainment", 50), ("Groceries", 30)]
    assert p.cut_total == pytest.approx(180) and p.extra_income == pytest.approx(120) and p.status == "income"
    assert all(x.name != "Rent" for x in p.cuts)
    assert p.reachable_by_deadline == pytest.approx((1000 + 180) * 365 / 30.44)
    assert p.eta_with_cuts > YEAR


def test_cuts_are_enough():
    p = make(TODAY, YEAR, target=1100 * 365 / 30.44, progress=0, income=2000, lines=lines())   # 100 missing
    assert p.status == "cuts" and [(x.name, x.cut) for x in p.cuts] == [("Food & Dining", 100)] and p.extra_income == 0


def test_already_there_and_the_dates():
    assert make(TODAY, YEAR, target=500, progress=600, income=0, lines=[]).status == "reached"
    assert deadline_error(TODAY, None) and deadline_error(TODAY, date(2026, 1, 10))
    assert deadline_error(TODAY, date(2057, 1, 1)) and deadline_error(TODAY, YEAR) is None
