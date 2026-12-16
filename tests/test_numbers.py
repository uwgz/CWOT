"""The numbers people read: short amounts, comparisons and shares that are right to the last digit."""
from datetime import date

from app.extensions import db
from app.models import Employee
from app.utils.money import short
from app.utils.periods import same_days_last_month


def test_short_amounts_never_show_1000k_and_drop_useless_zeros():
    assert short(999_600, "RWF") == "1M"                  # not "1000K"
    assert short(999_400, "RWF") == "999K"
    assert short(1_500_000, "RWF") == "1.5M"              # not "1.50M"
    assert short(2_810_000, "RWF") == "2.81M" and short(2_000_000, "RWF") == "2M"
    assert short(1_234_000_000, "RWF") == "1.23B"
    assert short(-36_000, "RWF") == "−36K"                # a real minus sign
    assert short(9_999, "RWF") == "9,999"


def test_this_month_so_far_is_compared_with_the_same_days_of_last_month():
    assert same_days_last_month(date(2026, 12, 7)) == (date(2026, 11, 1), date(2026, 11, 8))
    assert same_days_last_month(date(2026, 3, 31)) == (date(2026, 2, 1), date(2026, 3, 1))   # all of February
    assert same_days_last_month(date(2027, 1, 15)) == (date(2026, 12, 1), date(2026, 12, 16))


def test_the_dashboard_counts_a_salary_paid_in_parts_correctly(make_user):
    from app.models.business.payroll import period_key
    from app.routes.business.dashboard.services import dashboard_data
    from app.routes.business.finance.services import pay_salary

    boss = make_user()
    marie = Employee(business_id=boss.business_id, first_name="Marie", last_name="Uwera", job_title="Cashier", salary=300000)
    eric = Employee(business_id=boss.business_id, first_name="Eric", last_name="N", job_title="Driver", salary=200000)
    owner = Employee(business_id=boss.business_id, first_name="Jean", last_name="Habimana", job_title="Director", salary=0)
    db.session.add_all([marie, eric, owner])
    db.session.flush()
    this = period_key(date.today())
    pay_salary(boss, marie, period=this, paid_on=date.today(), amount=100000)           # a part only
    pay_salary(boss, eric, period=this, paid_on=date.today(), bonus=10000)              # all of it, and a bonus
    db.session.commit()
    p = dashboard_data(boss.business_id)["payroll"]
    assert p["staff_count"] == 2                          # the owner on 0 is not someone to pay
    assert p["paid_count"] == 1                           # Eric; Marie only got a part
    assert p["remaining"] == 200000                       # what is left of Marie's salary, not all of it
    assert p["paid_amount"] == 100000 + 210000
    assert p["unpaid"] == ["Marie Uwera (part paid)"]
