"""AI suggests: the arithmetic (app/insights/stats.py) and the Personal analysis (app/insights/personal.py).
No database and no AI: these check every number the page can show."""
from datetime import date, timedelta

import pytest

from app.insights import stats
from app.insights.personal import Goal, Loan, PersonalData, Txn, analyse

TODAY = date(2026, 12, 13)


def ago(days):
    return TODAY - timedelta(days=days)


# ---------------------------------------------------------------- stats

def test_median_and_trimmed_mean_ignore_one_big_month():
    months = [1000, 1100, 900, 1050, 9000]
    assert stats.median(months) == 1050
    assert stats.trimmed_mean(months) == pytest.approx((1000 + 1050 + 1100) / 3)
    assert stats.median([]) == 0.0
    assert stats.median([1, 2, 3, 4]) == 2.5


def test_percentile_is_linear_between_ranks():
    assert stats.percentile([10, 20, 30, 40, 50], 50) == 30
    assert stats.percentile([10, 20, 30, 40, 50], 10) == pytest.approx(14)
    assert stats.percentile([7], 90) == 7


def test_theil_sen_finds_the_line_and_one_odd_month_does_not_tip_it():
    slope, intercept = stats.theil_sen([100, 110, 120, 130, 140])
    assert (slope, intercept) == (10, 100)
    slope, _ = stats.theil_sen([100, 110, 900, 130, 140])
    assert slope == 10


def test_mad_z_flags_the_outlier_only():
    values = [20, 22, 19, 21, 23, 20, 250]
    assert stats.mad_z(250, values) > 3.5
    assert abs(stats.mad_z(22, values)) < 3.5


def test_bootstrap_is_repeatable_and_exact_for_a_steady_history():
    steady = [10.0] * 28
    paces = stats.block_bootstrap(steady, 7, 200, seed=1)
    assert all(p == pytest.approx(10 * 30.44) for p in paces)
    uneven = [0.0] * 27 + [3000.0]
    assert stats.block_bootstrap(uneven, 7, 300, seed=5) == stats.block_bootstrap(uneven, 7, 300, seed=5)


def test_a_whole_loan_rate_becomes_a_yearly_rate():
    assert stats.per_year(10, date(2026, 1, 1), date(2027, 1, 1)) == pytest.approx(10)
    six_months = stats.per_year(10, date(2026, 1, 1), date(2026, 7, 2))
    assert six_months == pytest.approx((1.1 ** (365 / 182) - 1) * 100)
    assert stats.per_year(1, date(2026, 1, 1), date(2026, 1, 3)) < 13      # a 2-day loan counts as a month


# ---------------------------------------------------------------- personal

def salary_and_spending(days, salary=4000, every=30, daily_spend=60, category="Groceries"):
    """A pay day every `every` days and the same spending each day, for `days` days up to today."""
    out = []
    for d in range(days):
        day = ago(d)
        if d % every == 0:
            out.append(Txn(day, salary, "Salary"))
        out.append(Txn(day, -daily_spend, category))
    return out


def test_the_pace_is_the_dashboards_and_never_less_than_a_month():
    """8 days of history: what was saved counts as one month's (1,500), never × 30 ÷ 8 (5,708 a month)."""
    txns = [Txn(ago(7), 2000, "Salary"), Txn(ago(3), -400, "Groceries"), Txn(ago(0), -100, "Food & Dining")]
    r = analyse(PersonalData(TODAY, "CAD", txns))
    assert r.facts["pace_days"].value == 30
    assert r.facts["pace"].value == pytest.approx(1500 / 30 * 30.44)


def test_one_salary_today_is_not_a_salary_every_day():
    r = analyse(PersonalData(TODAY, "CAD", [Txn(ago(0), 800, "Salary"), Txn(ago(0), -20, "Transport")]))
    assert r.facts["pace"].value == pytest.approx(780 / 30 * 30.44)          # ≈ 791 a month, not 23,743
    assert r.level == "starting"
    assert any(a.kind == "keep_recording" for a in r.actions)


def test_no_history_says_only_keep_recording():
    r = analyse(PersonalData(TODAY, "CAD", []))
    assert [a.kind for a in r.actions] == ["keep_recording"]


def test_goal_date_is_what_is_left_divided_by_the_pace():
    txns = salary_and_spending(120)
    r = analyse(PersonalData(TODAY, "CAD", txns, liquid=20000, goal=Goal(50000, 20000)))
    pace = r.facts["pace"].value
    assert r.facts["eta_months"].value == pytest.approx(30000 / pace)
    assert r.facts["eta"].value == TODAY + timedelta(days=round(30000 / pace * 30.44))
    assert r.facts["pace_low"].value <= pace <= r.facts["pace_high"].value + 1e-9
    assert r.ordered()[0].kind in ("goal_eta", "goal_plan", "goal_on_track")


def test_a_category_cut_moves_the_goal_date_by_the_right_amount():
    txns = salary_and_spending(120) + [Txn(ago(d), -20, "Food & Dining") for d in range(120)]
    r = analyse(PersonalData(TODAY, "CAD", txns, liquid=20000, goal=Goal(50000, 20000)))
    cut = next(a for a in r.actions if a.kind == "goal_cut")
    i = cut.id[-1]
    dining = r.facts[f"cut{i}_month"].value
    assert r.facts[f"cut{i}_category"].value == "Food & Dining"
    assert dining == pytest.approx(20 * 30.44)
    saves = r.facts[f"cut{i}_saves"].value
    assert saves == pytest.approx(dining * 0.40)
    pace = r.facts["pace"].value
    assert r.facts[f"cut{i}_sooner"].value == pytest.approx(30000 / pace - 30000 / (pace + saves))


def test_a_target_date_gives_the_needed_pace_and_a_plan():
    txns = salary_and_spending(120) + [Txn(ago(d), -30, "Entertainment & Leisure") for d in range(120)]
    target = date(2027, 12, 13)
    r = analyse(PersonalData(TODAY, "CAD", txns, liquid=20000, goal=Goal(60000, 20000, target=target)))
    months = stats.months_between(TODAY, target)
    assert r.facts["needed_pace"].value == pytest.approx(40000 / months)
    plan = next(a for a in r.actions if a.kind == "goal_plan")
    gap = r.facts["pace_gap"].value
    assert gap == pytest.approx(40000 / months - r.facts["pace"].value)
    if "plan_cut_pct" in plan.facts:
        assert r.facts["plan_cut_pct"].value == pytest.approx(gap / r.facts["flexible_month"].value * 100)
    else:
        assert r.facts["plan_extra_income"].value == pytest.approx(gap - r.facts["plan_max_cuts"].value)


def test_overspending_comes_first_with_the_cut_that_stops_it():
    txns = salary_and_spending(100, salary=2000, daily_spend=50) + \
           [Txn(ago(d), -40, "Food & Dining") for d in range(100)]
    r = analyse(PersonalData(TODAY, "CAD", txns, liquid=500))
    first = r.ordered()[0]
    assert first.level == "urgent"
    over = r.facts["overspend"].value
    assert over == pytest.approx(-r.facts["pace"].value)
    assert r.facts["breakeven_cut_pct"].value == pytest.approx(min(100, over / r.facts["flexible_month"].value * 100))


def test_the_cash_cushion_is_three_months_of_essentials():
    txns = salary_and_spending(120, daily_spend=50)
    r = analyse(PersonalData(TODAY, "CAD", txns, liquid=1000))
    essential = r.facts["essential_month"].value
    assert essential == pytest.approx(50 * 30.44)
    assert r.facts["cushion_months"].value == pytest.approx(1000 / essential)
    assert r.facts["cushion_gap"].value == pytest.approx(3 * essential - 1000)
    assert any(a.kind == "build_cushion" and a.level == "urgent" for a in r.actions)


def test_overdue_loans_come_before_higher_rates():
    loans = [Loan("Aline", True, 500, 30, ago(400), ago(10)),                    # overdue
             Loan("Bank", True, 5000, 40, ago(100), TODAY + timedelta(days=265))]  # higher rate, not due
    r = analyse(PersonalData(TODAY, "CAD", salary_and_spending(60), loans=loans))
    assert r.facts["loan_first"].value == "Aline"
    assert r.facts["loan_first"].private
    assert next(a for a in r.actions if a.kind == "loan_overdue").level == "urgent"


def test_without_a_goal_it_works_out_the_savings_rate():
    txns = salary_and_spending(120, salary=3000, daily_spend=90)
    r = analyse(PersonalData(TODAY, "CAD", txns, liquid=50000))
    income, spend = r.facts["income_month"].value, r.facts["spend_month"].value
    assert r.facts["savings_rate"].value == pytest.approx((income - spend) / income * 100)
    assert r.facts["savings_rate_extra"].value == pytest.approx(0.2 * income - (income - spend))


def test_rising_spending_needs_three_full_months():
    txns = []
    for i, month in enumerate([(2026, 8), (2026, 9), (2026, 10), (2026, 11)]):
        txns.append(Txn(date(*month, 1), 5000, "Salary"))
        txns.append(Txn(date(*month, 5), -(1000 + 200 * i), "Groceries"))
    r = analyse(PersonalData(TODAY, "CAD", txns, liquid=50000))
    assert r.facts["spend_rise"].value == pytest.approx(200)
    assert r.facts["trend_months"].value == 4


def test_one_offs_are_found_and_the_pace_without_them_is_given():
    txns = [Txn(ago(d), -20, "Groceries") for d in range(0, 60, 3)] + [Txn(ago(5), -900, "Groceries"),
                                                                       Txn(ago(59), 3000, "Salary")]
    r = analyse(PersonalData(TODAY, "CAD", txns, liquid=50000))
    assert r.facts["oneoff_count"].value == 1
    days = r.facts["pace_days"].value
    assert r.facts["pace_without"].value == pytest.approx((r.facts["pace"].value / 30.44 * days + 900) / days * 30.44)


def test_the_same_history_always_gives_the_same_range():
    txns = salary_and_spending(90)
    a = analyse(PersonalData(TODAY, "CAD", txns, goal=Goal(9000, 0)))
    b = analyse(PersonalData(TODAY, "CAD", list(txns), goal=Goal(9000, 0)))
    assert a.facts["pace_low"].value == b.facts["pace_low"].value
    assert a.facts["pace_high"].value == b.facts["pace_high"].value
    assert a.facts["eta"].value == b.facts["eta"].value
