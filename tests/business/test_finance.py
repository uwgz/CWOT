from datetime import date

from app.extensions import db
from app.models import Employee, Role, SalaryPayment, Transaction
from app.models.business.payroll import period_key, period_label, shift_period


def money(prefix, **overrides):
    data = {"amount": "85000", "occurred_on": date.today().isoformat(), "category": "Rent & utilities",
            "party": "ISP", "description": "Internet – November"}
    data.update(overrides)
    return {f"{prefix}-{key}": value for key, value in data.items()}


def add_employee(user, salary=350000, first="Marie"):
    e = Employee(business_id=user.business_id, first_name=first, last_name="Uwera", job_title="Cashier", salary=salary)
    db.session.add(e)
    db.session.commit()
    return e


def salary(employee, **overrides):
    data = {"employee_id": str(employee.id), "period": period_key(date.today()), "paid_on": date.today().isoformat(),
            "basic": "350000", "bonus": "20000", "return_to": "finance"}
    data.update(overrides)
    return data


def test_record_expense_and_income(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.post("/kigaliretail/finance/expense", data=money("expense")).status_code == 302
    assert client.post("/kigaliretail/finance/income", data=money("income", category="Service fees", description="Delivery fees", amount="60000")).status_code == 302
    kinds = sorted((t.kind, t.amount) for t in Transaction.query.all())
    assert kinds == [("expense", 85000), ("income", 60000)]
    page = client.get("/kigaliretail/finance/").data
    assert b"Internet \xe2\x80\x93 November" in page and b"Delivery fees" in page


def test_money_validation(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/finance/expense", data=money("expense", amount="", description=""))
    assert res.status_code == 422 and b"Enter an amount" in res.data and b"Add a short description" in res.data
    assert b'id="expenseModal" data-autofocus' in res.data
    assert Transaction.query.count() == 0


def test_pay_salary(client, make_user, sign_in):
    user = make_user()
    marie = add_employee(user)
    sign_in()
    res = client.post("/kigaliretail/finance/salary", data=salary(marie))
    assert res.status_code == 302
    payment = SalaryPayment.query.one()
    assert payment.net == 370000 and payment.basic == 350000 and payment.bonus == 20000
    tx = Transaction.query.one()
    assert tx.kind == "salary" and tx.amount == payment.net and tx.source_id == payment.id


def test_one_salary_payment_per_month(client, make_user, sign_in):
    user = make_user()
    marie = add_employee(user)
    sign_in()
    client.post("/kigaliretail/finance/salary", data=salary(marie))
    res = client.post("/kigaliretail/finance/salary", data=salary(marie, extra_payment="y"))   # no way round it
    assert res.status_code == 422 and b"already fully paid" in res.data
    assert SalaryPayment.query.count() == 1


def test_a_salary_can_be_paid_in_parts_but_never_more_than_agreed(client, make_user, sign_in):
    user = make_user()
    marie = add_employee(user, salary=100000)
    sign_in()
    assert client.post("/kigaliretail/finance/salary", data=salary(marie, amount="50000", bonus="0")).status_code == 302
    first = SalaryPayment.query.one()
    assert (first.basic, first.net) == (50000, 50000) and "part: 50,000 RWF of 100,000 RWF paid" in first.transaction.description
    res = client.post("/kigaliretail/finance/salary", data=salary(marie, amount="60000", bonus="0"))     # too much
    assert res.status_code == 422 and b"Only 50,000 RWF" in res.data and SalaryPayment.query.count() == 1
    assert client.post("/kigaliretail/finance/salary", data=salary(marie, amount="30000", bonus="5000")).status_code == 302
    page = client.get("/kigaliretail/finance/").get_data(as_text=True)
    assert "0 of 1 paid" in page                                                  # 80,000 of 100,000: not yet paid
    client.post("/kigaliretail/finance/salary", data=salary(marie, bonus="0"))     # no amount: all that is left
    assert [p.basic for p in SalaryPayment.query.order_by(SalaryPayment.id)] == [50000, 30000, 20000]
    assert "1 of 1 paid" in client.get("/kigaliretail/finance/").get_data(as_text=True)
    res = client.post("/kigaliretail/finance/salary", data=salary(marie, amount="1", bonus="0"))
    assert res.status_code == 422 and b"already fully paid" in res.data


def test_salary_amount_cannot_be_changed(client, make_user, sign_in):
    """Whatever is posted, the salary is the employee's monthly salary; extra money only as a bonus."""
    user = make_user()
    marie = add_employee(user, salary=350000)
    sign_in()
    client.post("/kigaliretail/finance/salary", data=salary(marie, basic="9000000", bonus="0"))
    assert SalaryPayment.query.one().net == 350000

    nosalary = add_employee(user, salary=0, first="Zero")
    res = client.post("/kigaliretail/finance/salary", data=salary(nosalary))
    assert res.status_code == 422 and b"no monthly salary set" in res.data


def test_pay_from_employees_page_returns_there(client, make_user, sign_in):
    user = make_user()
    marie = add_employee(user)
    sign_in()
    res = client.post("/kigaliretail/finance/salary", data=salary(marie, return_to="employees"))
    assert res.headers["Location"].endswith("/kigaliretail/employees/")
    page = client.get("/kigaliretail/employees/").data
    assert b"Recent salary payments" in page and b"Marie Uwera" in page


def test_cannot_pay_another_businesss_employee(client, make_user, sign_in):
    other = make_user(business="Kigali Agro", username="eric.n", name="Eric N")
    eric = add_employee(other, first="Eric")
    make_user()
    sign_in()
    res = client.post("/kigaliretail/finance/salary", data=salary(eric))
    assert res.status_code == 422  # not in this business's list
    assert SalaryPayment.query.count() == 0


def test_staff_dont_open_finance(client, make_user, sign_in):
    make_user(username="aline.u", role=Role.STAFF, name="Aline U")
    sign_in(username="aline.u")
    assert client.get("/kigaliretail/finance/").status_code == 403
    assert client.post("/kigaliretail/finance/expense", data=money("expense")).status_code == 403
    assert b"Pay salary" not in client.get("/kigaliretail/employees/").data


def test_period_and_kind_filters(client, make_user, sign_in):
    make_user()
    sign_in()
    old = date(date.today().year - 1, 6, 15).isoformat()
    client.post("/kigaliretail/finance/expense", data=money("expense", description="Old bill", occurred_on=old))
    client.post("/kigaliretail/finance/expense", data=money("expense", description="New bill"))
    client.post("/kigaliretail/finance/income", data=money("income", category="Other", description="Gift"))
    last_days = client.get("/kigaliretail/finance/").data                            # the last 7 days, like the Dashboard
    assert b"New bill" in last_days and b"Old bill" not in last_days and b"365 days" in last_days
    assert b"Old bill" in client.get("/kigaliretail/finance/?period=all").data
    assert b"Old bill" not in client.get("/kigaliretail/finance/?period=this_month").data   # old links: the 7 days
    only_income = client.get("/kigaliretail/finance/?kind=income").data
    assert b"Gift" in only_income and b"New bill" not in only_income
    assert b"New bill" in client.get("/kigaliretail/finance/?q=new").data


def test_period_helpers():
    assert period_label("2026-11") == "November 2026"
    assert shift_period("2026-01", -1) == "2025-12" and shift_period("2026-12", 1) == "2027-01"


def test_profit_counts_stock_cost_only_when_sold(client, make_user, sign_in):
    from app.routes.business.finance.profit import profit_by_product, profit_summary
    from tests.business.test_sales import sale_data

    user = make_user()
    sign_in()
    # Buy 10 bags at 38,000 (cash out 380,000), sell 2 at 46,000
    from tests.business.test_stock import purchase
    assert client.post("/kigaliretail/stock/buy", data=purchase(name="Rice 50kg", quantity="10", unit_cost="38000")).status_code == 302
    from app.models import Product
    rice = Product.query.one()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 2, 46000)]))
    assert client.post("/kigaliretail/finance/expense", data=money("expense", amount="50000")).status_code == 302

    pl = profit_summary(user.business_id)
    assert pl["sales"] == 92000 and pl["cogs"] == 76000 and pl["gross"] == 16000
    assert pl["running_total"] == 50000 and pl["net"] == -34000          # stock purchase is NOT a running cost
    assert profit_by_product(user.business_id) == [
        {"product_id": rice.id, "name": "Rice 50kg", "quantity": 2, "revenue": 92000, "cost": 76000, "profit": 16000,
         "margin": 16000 * 100 / 92000}]
    page = client.get("/kigaliretail/finance/").data
    assert b"Profit &amp; loss" in page and b"Net loss" in page


def test_loss_capacity_burn_rate_and_runway(app, make_user):
    """Worked example: net cash 9M, reserve 3 × 500K = 1.5M, capacity 7.5M over 12 months = 625K a month."""
    from datetime import datetime, timedelta, timezone

    from app.models import FinanceSettings
    from app.routes.business.finance.capacity import loss_capacity
    from app.routes.business.finance.profit import profit_summary

    user = make_user()
    b = user.business_id
    earlier = datetime.now(timezone.utc) - timedelta(days=1)
    for month in (8, 9, 10):                                   # Aug, Sep, Oct 2026: the 3 full months before Nov 7
        day = date(2026, month, 15)
        for kind, category, amount in (("expense", "Rent & utilities", 300000), ("salary", "Salaries", 200000),
                                       ("income", "Service fees", 100000)):
            db.session.add(Transaction(business_id=b, kind=kind, category=category, description="x", amount=amount,
                                       occurred_on=day, source="manual", created_at=earlier))
    # Financing is cash but not burn or profit
    db.session.add(Transaction(business_id=b, kind="fin_in", category="Owner investment", description="Capital",
                               amount=5_000_000, occurred_on=date(2026, 9, 1), source="manual", created_at=earlier))
    db.session.add(FinanceSettings(business_id=b, cash_on_hand=10_000_000, debts=1_000_000, reserve_months=3, target_months=12,
                                   cash_set_at=datetime.now(timezone.utc) - timedelta(hours=1)))
    db.session.commit()

    c = loss_capacity(b, today=date(2026, 11, 7))
    assert c["months_measured"] == 3
    assert c["burn"] == 400000 and c["avg_operating"] == 500000
    assert c["avg_running"] == 300000 and c["avg_salaries"] == 200000
    assert (c["window_start"], c["window_end"]) == (date(2026, 8, 1), date(2026, 10, 31))
    assert c["net_cash"] == 9_000_000 and c["reserve"] == 1_500_000 and c["capacity"] == 7_500_000
    assert c["affordable"] == 625000 and c["headroom"] == 225000 and c["status"] == "within"
    assert c["runway_months"] == 22.5 and c["reserve_in_months"] == 18.75
    assert profit_summary(b, date(2026, 8, 1), date(2026, 11, 1))["net"] == -1_200_000   # owner money isn't profit

    # A loan received after the cash was counted: more cash, more debt, same net cash and burn
    db.session.add(Transaction(business_id=b, kind="fin_in", category="Loan received", description="Bank loan",
                               amount=2_000_000, occurred_on=datetime.now(timezone.utc).date(), source="manual"))
    db.session.commit()
    c = loss_capacity(b, today=date(2026, 11, 7))
    assert c["cash"] == 12_000_000 and c["debts"] == 3_000_000 and c["net_cash"] == 9_000_000 and c["burn"] == 400000

    # Spending more than affordable: over the limit
    s = FinanceSettings.query.one()
    s.target_months = 24                                        # 7.5M / 24 = 312,500 < 400,000
    db.session.commit()
    c = loss_capacity(b, today=date(2026, 11, 7))
    assert c["status"] == "over" and c["headroom"] == 312500 - 400000

    # An older expense typed in after the count was already out of the counted cash: not taken off twice
    db.session.add(Transaction(business_id=b, kind="expense", category="Transport", description="Old taxi receipt",
                               amount=50_000, occurred_on=date(2026, 8, 3), source="manual"))
    db.session.commit()
    assert loss_capacity(b, today=date(2026, 11, 7))["cash"] == 12_000_000


def test_cash_position_form(client, make_user, sign_in):
    make_user()
    sign_in()
    assert b"Enter cash position" in client.get("/kigaliretail/finance/").data
    res = client.post("/kigaliretail/finance/cash", data={"cash_on_hand": "", "debts": "0", "reserve_months": "3", "target_months": "12"})
    assert res.status_code == 422 and b'id="cashModal" data-autofocus' in res.data
    res = client.post("/kigaliretail/finance/cash", data={"cash_on_hand": "25000000", "debts": "2000000", "reserve_months": "3", "target_months": "12"})
    assert res.status_code == 302
    assert b"Can afford to lose" in client.get("/kigaliretail/finance/").data
    notes = client.get("/kigaliretail/notes/").data                                    # the worked numbers live in Notes
    assert b"Your numbers today" in notes and b"23,000,000" in notes       # net cash


def test_finance_periods_are_the_dashboards():
    from app.routes.business.dashboard.services import RANGES
    from app.utils.periods import DAY_PERIODS, day_range

    assert [label for _, label in DAY_PERIODS] == [label for _, label in RANGES]
    start, end, label = day_range("7", today=date(2026, 12, 6))
    assert start == date(2026, 11, 30) and end == date(2026, 12, 7) and label == "Nov 30 – Dec 6, 2026"
    assert day_range("all", today=date(2026, 12, 6))[0] is None
    assert day_range("this_month", today=date(2026, 12, 6))[0] == date(2026, 11, 7)    # old links: 30 days
    assert day_range("yesterday", today=date(2026, 12, 6))[:2] == (date(2026, 12, 5), date(2026, 12, 6))



def test_managers_see_finance_and_add_expenses_only(client, make_user, sign_in):
    """Managers see the whole Finance page but the cash (How much loss can we afford); they record expenses and
    rental money, not income or salaries, and change nothing already recorded."""
    from app.models import Role, Transaction

    make_user()
    make_user(username="mia.m", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    sign_in()
    client.post("/kigaliretail/finance/income", data=money("income", category="Other", description="Gift"))
    client.post("/firm/logout")
    from flask import g
    g.pop("_login_user", None)
    sign_in(username="mia.m")
    page = client.get("/kigaliretail/finance/")
    html = page.get_data(as_text=True)
    assert page.status_code == 200 and "Gift" in html
    assert 'data-open-modal="expenseModal"' in html and 'data-open-modal="rentalModal"' in html
    assert 'data-open-modal="incomeModal"' not in html and 'data-open-modal="salaryModal"' not in html
    assert "How much loss can we afford" not in html and 'data-open-modal="entryModal"' not in html
    client.post("/kigaliretail/finance/expense", data=money("expense", description="Fuel"))
    assert Transaction.query.filter_by(description="Fuel").count() == 1
    assert client.post("/kigaliretail/finance/income", data=money("income", category="Other", description="Tip")).status_code == 403
    tx = Transaction.query.filter_by(description="Gift").one()
    assert client.post(f"/kigaliretail/finance/entries/{tx.id}/delete").status_code == 403
    assert client.post("/kigaliretail/finance/cash", data={"cash": "1000"}).status_code == 403


def test_a_salary_entry_says_only_the_month(make_user):
    """Who was paid is in Paid to; the description is the month (and the part, when only part is paid)."""
    from app.routes.business.finance.services import pay_salary

    boss = make_user()
    marie = Employee(business_id=boss.business_id, first_name="Marie", last_name="Uwera", job_title="Cashier", salary=300000)
    eric = Employee(business_id=boss.business_id, first_name="Eric", last_name="N", job_title="Driver", salary=200000)
    db.session.add_all([marie, eric])
    db.session.flush()
    full = pay_salary(boss, eric, period="2026-11", paid_on=date(2026, 11, 28))
    part = pay_salary(boss, marie, period="2026-11", paid_on=date(2026, 11, 28), amount=100000)
    db.session.commit()
    assert db.session.get(Transaction, full.transaction_id).description == "November 2026"
    assert db.session.get(Transaction, part.transaction_id).description.startswith("November 2026 (part: ")
    assert db.session.get(Transaction, full.transaction_id).party == "Eric N"

