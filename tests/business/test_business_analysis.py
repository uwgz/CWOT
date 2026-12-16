"""BusinessAnalysis (app/insights/business_analysis.py) with a hardware shop's real records (its reports of 14
December 2026): every number it works out, checked by hand. No database: the inputs are built here."""
from datetime import date, timedelta

import pytest

from app.insights.business_analysis import (BusinessAnalysis, Employee, Movement, MoneyEntry, Order, OrderLine,
                                            SalaryPaid, StockItem)

DEC13 = date(2026, 12, 13)


def hardware_shop(today=DEC13, more_sales=(), paid=()):
    stock = [StockItem("AMAB3954", "Amabati Ifarasi", 29, 8, 13_000, 15_750, 377_000),
             StockItem("AMAB4011", "Amabati Tembo", 30, 8, 10_500, 12_750, 315_000)]
    movements = [Movement(date(2026, 11, 10), "SIME0001", "purchase", 20, 340_000),
                 Movement(DEC13, "AMAB3954", "purchase", 30, 390_000),
                 Movement(DEC13, "AMAB4011", "purchase", 30, 315_000),
                 Movement(DEC13, "AMAB3954", "sale", -1, 13_000)]
    orders = [Order("S-INV-21", DEC13, "Walk-in customer", "delivered", 15_750, [OrderLine("AMAB3954", 1, 15_750)])]
    for day, n in more_sales:
        orders.append(Order(f"S-{day}", day, "Walk-in customer", "delivered", 15_750 * n,
                            [OrderLine("AMAB3954", n, 15_750 * n)]))
        movements.append(Movement(day, "AMAB3954", "sale", -n, 13_000 * n))
    money = [MoneyEntry(date(2026, 11, 10), "expense", "Stock purchases", "stock_movement", 340_000),
             MoneyEntry(date(2026, 12, 9), "expense", "Rent & utilities", "manual", 160_000, 4, date(2027, 1, 1)),
             MoneyEntry(date(2026, 12, 10), "property", "Equipment", "rental_purchase", 109_000, 36),
             MoneyEntry(date(2026, 12, 31), "deprec", "Depreciation of equipment", "depreciation", 3_027),
             MoneyEntry(DEC13, "income", "Sales", "sale", 15_750)]
    employees = [Employee(1, date(2026, 12, 1), 100_000), Employee(2, date(2026, 12, 1), 5_000)]
    salaries = [SalaryPaid("2026-12", 1, 100_000)] + list(paid)
    return BusinessAnalysis(today=today, currency="RWF", orders=orders, stock=stock, movements=movements, money=money,
                            employees=employees, salaries_paid=salaries, customers=0)


def test_the_dates_come_from_the_records():
    d = hardware_shop().dates()
    assert (d["first_sale"], d["first_stock"], d["first_record"]) == (DEC13, date(2026, 11, 10), date(2026, 11, 10))
    assert d["days_of_sales"] == 1 and d["window_start"] == DEC13


def test_sales_cost_and_margin_match_the_reports():
    a = hardware_shop()
    assert a.sales()["sales"] == 15_750 and a.cogs() == 13_000
    m = a.margins()["AMAB3954"]
    assert (m["sold"], m["sales"], m["cost"]) == (1, 15_750, 13_000)
    assert m["margin"] == pytest.approx(2_750 / 15_750 * 100)


def test_rent_paid_in_december_for_january_to_april_counts_from_january():
    a = hardware_shop(today=date(2027, 1, 31), more_sales=[(date(2027, 1, d), 1) for d in range(2, 31, 2)])
    december = a.costs(date(2026, 12, 1), date(2027, 1, 1))["running"]
    january = a.costs(date(2027, 1, 1), date(2027, 2, 1))["running"]
    assert "Rent & utilities" not in december                     # paid on Dec 9, but it is January's to April's rent
    assert january["Rent & utilities"] == 40_000                  # 160,000 ÷ 4
    assert "Depreciation of equipment" not in january             # January's entry is written once January is over
    assert december["Depreciation of equipment"] == 3_027         # December's entry, from Finance


def test_equipment_counts_through_its_depreciation_entries_only():
    assert "Depreciation of equipment" not in hardware_shop().costs()["running"]   # window: Dec 13; the entry is Dec 31
    assert "Equipment" not in hardware_shop(today=date(2027, 1, 31)).costs(date(2026, 12, 1), date(2027, 1, 1))["running"]


def test_the_team_and_its_salaries_month_by_month():
    t = hardware_shop().team()
    assert t["employees"] == 2 and t["payroll_month"] == 105_000
    assert t["periods"] == []                                      # December isn't over: nothing is late
    t = hardware_shop(today=date(2027, 1, 5)).team()
    assert t["periods"] == [("2026-12", 105_000, 100_000)]          # 5,000 of December still to pay


def test_one_day_of_sales_gives_only_the_too_early_card():
    r = hardware_shop().report()
    assert [a.kind for a in r.ordered()] == ["too_early"]
    assert r.facts["sales_total"].value == 15_750 and r.facts["payroll_month"].value == 105_000
    assert r.facts["stock_value"].value == 377_000 + 315_000


def test_after_thirty_days_the_rates_use_the_days_of_sales():
    sales = [(DEC13 + timedelta(days=k), 1) for k in range(1, 40)]
    a = hardware_shop(today=DEC13 + timedelta(days=40), more_sales=sales)
    d = a.dates()
    assert d["days_of_sales"] == 41 and d["window_days"] == 41
    p = a.profit()
    assert p["sales"] == 15_750 * 40
    assert p["per_month"]["sales"] == pytest.approx(15_750 * 40 * 30.44 / 41)
    assert p["per_month"]["salaries"] == pytest.approx(105_000)    # employed the whole window: a full month
    kinds = [x.kind for x in a.report().ordered()]
    assert "too_early" not in kinds and "salaries_unpaid" in kinds  # December's 5,000 is late by then


def test_a_team_that_started_13_days_ago_is_charged_13_days_not_70():
    """13 December, a test sale dated October 5: 70 days of sales, but the two employees started on December 1. The page
    charged 105,000 for each of the 70 days' months; only the days they were employed are owed."""
    a = hardware_shop(more_sales=[(date(2026, 10, 5), 1)])
    d = a.dates()
    assert d["window_days"] == 70
    t = a.team()
    assert t["owed_in_window"] == pytest.approx(105_000 * 13 / 30.44)          # Dec 1 to Dec 13
    p = a.profit()["per_month"]
    assert p["salaries"] == pytest.approx(105_000 * 13 / 70)                   # 19,500 a month over the 70 days
    r = a.report()
    assert r.facts["payroll_now"].value == 105_000                              # break-even: the months ahead
    assert r.facts["salaries_month"].value == pytest.approx(105_000 * 13 / 70)
