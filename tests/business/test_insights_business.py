"""AI suggests for CountWell Business: the arithmetic (app/insights/business.py). No database, no AI."""
from datetime import date, timedelta

import pytest

from app.insights import wording
from app.insights.business import BusinessData, Pnl, Product, analyse

TODAY = date(2026, 12, 13)
LONG_AGO = TODAY - timedelta(days=400)


def data(window, products=(), months=(), running=(), first=LONG_AGO):
    return BusinessData(TODAY, "RWF", first, window, list(months), list(products), list(running), first_sale=first)


def test_a_loss_gives_the_break_even_sales():
    # 90 days: sales 900,000, goods 600,000 (margin 1/3), running 300,000, salaries 150,000 → net −150,000
    r = analyse(data(Pnl(sales=900_000, cogs=600_000, running=300_000, salaries=150_000)))
    per_month = 30.44 / 90
    assert r.facts["loss_month"].value == pytest.approx(150_000 * per_month)
    breakeven = (300_000 + 150_000) * per_month / (1 / 3)
    assert r.facts["breakeven_sales"].value == pytest.approx(breakeven)
    assert r.facts["sales_gap"].value == pytest.approx(breakeven - 900_000 * per_month)
    assert r.ordered()[0].kind == "losing_money"


def test_a_profitable_business_gets_its_safety_margin():
    r = analyse(data(Pnl(sales=900_000, cogs=450_000, running=100_000, salaries=100_000)))
    per_month = 30.44 / 90
    breakeven = 200_000 * per_month / 0.5
    assert r.facts["safety_pct"].value == pytest.approx((900_000 * per_month - breakeven) / (900_000 * per_month) * 100)


def test_products_sold_below_cost_come_first():
    p = Product("P1", "Sugar 1kg", sold=100, revenue=90_000, cost=100_000)
    r = analyse(data(Pnl(sales=500_000, cogs=300_000), [p]))
    assert r.facts["under_loss"].value == pytest.approx(10_000 * 30.44 / 90)
    assert r.facts["under_first"].value == "Sugar 1kg" and r.facts["under_first"].private
    assert r.ordered()[0].kind == "below_cost"


def test_a_price_test_uses_the_break_even_rule():
    rice = Product("P1", "Rice 25kg", sold=100, revenue=400_000, cost=360_000)      # margin 10%, big seller
    oil = Product("P2", "Oil 5L", sold=50, revenue=100_000, cost=40_000)          # margin 60%
    r = analyse(data(Pnl(sales=500_000, cogs=400_000), [rice, oil]))
    a = next(a for a in r.actions if a.kind == "raise_price")
    assert r.facts["price1_product"].value == "Rice 25kg"
    assert r.facts["price1_drop"].value == pytest.approx(0.05 / (0.10 + 0.05) * 100)        # 33.3%
    assert r.facts["price1_extra"].value == pytest.approx(400_000 * 0.05 * 30.44 / 90)
    assert "product" in wording.local_names(a)


def test_dead_stock_and_overstock():
    old = TODAY - timedelta(days=200)
    dead = Product("P1", "Old shoes", quantity=40, unit_cost=5000, stock_value=200_000, last_sale=TODAY - timedelta(days=80),
                   since=old)
    slow = Product("P2", "Soap", quantity=900, unit_cost=500, stock_value=450_000, sold=180, revenue=180_000, cost=90_000,
                   last_sale=TODAY, since=old)                       # 2 a day, 450 days of stock
    r = analyse(data(Pnl(sales=180_000, cogs=90_000), [dead, slow]))
    assert r.facts["dead_value"].value == 200_000 and "dead_count" not in r.facts       # one: no count to show
    assert r.facts["over_first_days"].value == 450
    assert r.facts["over_value"].value == pytest.approx((450 - 60) * 2 * 500)


def test_the_reorder_point_and_the_order():
    daily = [3, 5, 4, 6, 2, 4, 4] * 4 + [3, 5]                         # 30 days of sales, mean 4
    p = Product("P1", "Milk", sku="MILK0001", quantity=20, unit_cost=800, stock_value=16_000, sold=120, revenue=150_000, cost=90_000,
                daily=daily, lead_days=5, last_sale=TODAY, since=LONG_AGO)
    r = analyse(data(Pnl(sales=150_000, cogs=90_000), [p], first=TODAY - timedelta(days=29)))
    mean = 4
    sd = (sum((x - mean) ** 2 for x in daily) / (len(daily) - 1)) ** 0.5
    point = mean * 5 + 1.65 * sd * 5 ** 0.5
    assert r.facts["restock_first_point"].value == round(point)
    assert r.facts["restock_first_order"].value == round(mean * (5 + 30) - 20)
    assert r.facts["restock_first_days"].value == 5
    assert r.restock == [("MILK0001", "Milk", 5)]


def test_rising_costs_need_three_months_and_must_outgrow_sales():
    months = [Pnl(sales=1_000_000, running=100_000 + 10_000 * i) for i in range(4)]
    r = analyse(data(Pnl(sales=900_000, cogs=450_000, running=120_000), months=months))
    assert r.facts["cost_rise_pct"].value == pytest.approx(10_000 / 115_000 * 100)


def test_names_never_go_to_the_ai_and_every_suggestion_has_words():
    rice = Product("P1", "Rice from Jean's farm", sold=100, revenue=400_000, cost=360_000)
    r = analyse(data(Pnl(sales=500_000, cogs=400_000, running=200_000), [rice]))
    ask = wording.request_for_ai(r.ordered(), r.facts, "RWF", "en", "business", wording.BUSINESS_SUMMARY_FACTS)
    import json
    assert "Jean" not in json.dumps(ask)
    for a in r.actions:
        w = wording.built_in(a)
        filled = wording.fill(w["title"] + " " + w["text"], wording.local_names(a), r.facts, "RWF")
        assert "{" not in filled, (a.kind, filled)


def test_nothing_recorded_says_keep_recording():
    r = analyse(data(Pnl(), first=None))
    assert [a.kind for a in r.actions] == ["keep_recording_b"]


# ---- A hardware shop, 13 December 2026 (its reports): what the page said, and must never say again -------

def hardware_shop(today):
    """Stock bought from Nov 10, rent for January–April paid on Dec 9, one sale on Dec 13 (1 Amabati Ifarasi at 15,750,
    cost 13,000), two employees at 105,000 a month, nothing paid yet."""
    since = date(2026, 12, 13)
    ifarasi = Product("P1", "Amabati Ifarasi", sku="AMAB3954", quantity=29, unit_cost=13_000, stock_value=377_000,
                      price=15_750, sold=1, revenue=15_750, cost=13_000, daily=[1], last_sale=since, since=since)
    tembo = Product("P2", "Amabati Tembo", sku="AMAB4011", quantity=30, unit_cost=10_500, stock_value=315_000,
                    price=12_750, since=since)
    window = Pnl(sales=15_750, cogs=13_000)              # from the first sale: the rent of Dec 9 is before it
    return BusinessData(today, "RWF", date(2026, 11, 10), window, [], [ifarasi, tembo], [], first_sale=since,
                        payroll_month=105_000, stock_value=7_205_900, sales_total=15_750)


@pytest.mark.parametrize("today", [date(2026, 12, 13), date(2026, 12, 14)])
def test_one_day_of_sales_is_never_turned_into_a_month(today):
    r = analyse(hardware_shop(today))
    kinds = [a.kind for a in r.actions]
    assert kinds == ["too_early"]                        # no loss, no break-even, no "1015 days of stock", no "1016%"
    assert r.level == "starting"
    assert r.facts["ready_on"].value == date(2027, 1, 11)
    text = wording.fill(" ".join(wording.built_in(r.actions[0]).values()), wording.local_names(r.actions[0]),
                        r.facts, "RWF")
    assert "for 15,750 RWF in all" in text and "105,000 RWF a month" in text


def test_a_products_pace_counts_only_its_days_in_stock():
    old = TODAY - timedelta(days=120)
    fresh = Product("P1", "Just bought", quantity=29, unit_cost=13_000, stock_value=377_000, sold=1, revenue=15_750,
                    cost=13_000, daily=[0] * 89 + [1], last_sale=TODAY, since=TODAY - timedelta(days=1))
    r = analyse(data(Pnl(sales=900_000, cogs=600_000), [fresh], first=old))
    assert "overstock" not in [a.kind for a in r.actions]


def test_one_months_pay_is_not_spread_over_the_days():
    """13 December: 100,000 paid for December, 70 days of sales, 105,000 of salaries a month. The page said only
    43,486 a month was paid and 61,514 was missing: one month's pay spread over 70 days. December isn't over, and the
    employees started on December 1: nothing is late."""
    opened = TODAY - timedelta(days=69)
    r = analyse(BusinessData(TODAY, "RWF", opened, Pnl(sales=600_000, cogs=400_000, running=50_000, salaries=100_000),
                             [], [], [], first_sale=opened, payroll_month=105_000,
                             salary_periods=[("2026-10", 0, 0), ("2026-11", 0, 0)]))
    assert "salaries_unpaid" not in [a.kind for a in r.actions]
    assert r.facts["salaries_month"].value == 105_000             # the team's monthly salaries, not 43,486
    per_month = 30.44 / 70
    margin = 200_000 / 600_000
    assert r.facts["breakeven_sales"].value == pytest.approx((50_000 * per_month + 105_000) / margin)
    assert r.facts["net_month"].value == pytest.approx(200_000 * per_month - 50_000 * per_month - 105_000)


def test_a_finished_month_paid_short_is_flagged():
    opened = TODAY - timedelta(days=120)
    r = analyse(BusinessData(TODAY, "RWF", opened, Pnl(sales=900_000, cogs=600_000), [], [], [], first_sale=opened,
                             payroll_month=105_000, salary_periods=[("2026-10", 105_000, 105_000),
                                                                    ("2026-11", 105_000, 100_000)]))
    assert r.ordered()[0].kind == "salaries_unpaid"
    assert r.facts["unpaid_total"].value == 5_000
    assert r.facts["unpaid_month"].value == date(2026, 11, 1)


def test_decimals_from_postgresql_are_fine():
    """PostgreSQL sends sums back as Decimal (seen on 13 December: Decimal × float crashed the page)."""
    from decimal import Decimal
    old = TODAY - timedelta(days=120)
    r = analyse(BusinessData(TODAY, "RWF", old, Pnl(sales=Decimal(900_000), cogs=Decimal(600_000)), [], [],
                             [("Rent", Decimal(120_000))], first_sale=old, payroll_month=Decimal(105_000),
                             sales_total=Decimal(900_000), stock_value=Decimal(50_000)))
    assert r.facts["salaries_month"].value == pytest.approx(105_000)


def test_salaries_bigger_than_the_whole_gross_profit_are_left_to_the_loss_card():
    """13 December: "Salaries are 1070% of gross profit" next to "Sales do not cover your costs": the same news, twice."""
    opened = TODAY - timedelta(days=69)
    r = analyse(BusinessData(TODAY, "RWF", opened, Pnl(sales=46_351, cogs=37_000, running=161_368), [], [], [],
                             first_sale=opened, payroll_month=105_000))
    kinds = [a.kind for a in r.actions]
    assert "losing_money" in kinds and "payroll" not in kinds
    assert r.facts["net_month"].value == pytest.approx((46_351 - 37_000 - 161_368) * 30.44 / 70 - 105_000)


def test_salaries_between_half_and_all_of_the_margin_get_their_card():
    opened = TODAY - timedelta(days=89)
    r = analyse(BusinessData(TODAY, "RWF", opened, Pnl(sales=3_000_000, cogs=2_000_000), [], [], [],
                             first_sale=opened, payroll_month=250_000))      # gross ≈ 338,222 a month: 74%
    assert r.facts["payroll_share"].value == pytest.approx(250_000 / (1_000_000 * 30.44 / 90) * 100)
