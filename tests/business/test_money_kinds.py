"""Stock and property bought are not expenses (app/models/business/finance.py): each has its own type in Finance,
counts in cash flow (money out) but never as a running cost."""
from datetime import date

from app.extensions import db
from app.models import RentalItem, Transaction
from app.routes.business.finance.capacity import loss_capacity
from app.routes.business.finance.profit import profit_summary
from app.routes.business.finance.rules import classify
from app.models.business.finance import MONEY_OUT_KINDS, kind_for, money_in, moves_cash
from app.routes.business.finance.page import FinancePage
from tests.business.test_finance import money
from tests.business.test_stock import purchase


def test_where_each_type_counts_in_profit():
    assert classify("stock", "Stock purchases", "stock_movement") is None          # cost of goods sold when it sells
    assert classify("stock", "Production costs", "production") is None
    assert classify("property", "Equipment", "rental_purchase") is None            # its depreciation entries instead
    assert classify("deprec", "Depreciation of equipment", "depreciation") == "running"
    assert classify("expense", "Rent & utilities", "manual") == "running"
    assert classify("sale", "Sales", "sale") is None                                # the order itself is counted
    assert classify("income", "Service fees", "manual") == "other_income"
    assert classify("salary", "Salary", "salary_payment") == "salaries"
    for kind in ("fin_in", "fin_out", "refund", "refund_in"):                       # cash, never profit
        assert classify(kind, "Anything", "manual") is None


def test_each_kind_knows_its_direction():
    assert kind_for("income", "Loan received") == "fin_in" and kind_for("expense", "Loan repayment") == "fin_out"
    assert kind_for("income", "Service fees") == "income" and kind_for("expense", "Rent & utilities") == "expense"
    assert [k for k in ("income", "fin_in", "refund_in", "expense", "salary", "stock", "property", "fin_out", "refund")
            if money_in(k)] == ["income", "fin_in", "refund_in"]
    assert not moves_cash("deprec") and "deprec" not in MONEY_OUT_KINDS          # depreciation: profit only


def test_stock_bought_shows_as_stock_and_isn_t_an_expense(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(quantity="10", unit_cost="38000"))
    client.post("/kigaliretail/finance/expense", data=money("expense", amount="50000"))
    tx = Transaction.query.filter_by(category="Stock purchases").one()
    assert tx.kind == "stock"
    page = client.get("/kigaliretail/finance/?period=all").get_data(as_text=True)
    assert "badge-info" in page and ">Stock<" in page                              # its type, not "Expense"
    stock_only = client.get("/kigaliretail/finance/?period=all&kind=stock").get_data(as_text=True)
    assert "P-INV" in stock_only and "EXP-" not in stock_only
    expenses_only = client.get("/kigaliretail/finance/?period=all&kind=expense").get_data(as_text=True)
    assert "P-INV" not in expenses_only
    pl = profit_summary(user.business_id)
    assert pl["running_total"] == 50000 and pl["cogs"] == 0                       # nothing sold: no cost of goods yet
    cap = loss_capacity(user.business_id)
    expected = 50000 / cap["months_measured"]       # only the expense is a running cost
    assert abs(cap["avg_running"] - expected) <= 1
    assert cap["avg_cash_out"] * cap["months_measured"] >= 380000 + 50000 - cap["months_measured"]   # both are cash out


def test_owner_money_and_loans_have_their_own_type(app, client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post("/kigaliretail/finance/income", data=money("income", amount="1000000", category="Loan received"))
    client.post("/kigaliretail/finance/income", data=money("income", amount="5000", category="Owner investment"))
    assert Transaction.query.count() == 1                     # owner money: only through Finance → Owners
    client.post("/kigaliretail/finance/income", data=money("income", amount="200000", category="Service fees"))
    client.post("/kigaliretail/finance/expense", data=money("expense", amount="300000", category="Loan repayment"))
    client.post("/kigaliretail/finance/expense", data=money("expense", amount="50000"))
    kinds = sorted(t.kind for t in Transaction.query)
    assert kinds == ["expense", "fin_in", "fin_out", "income"]
    from tests.business.test_page_classes import signed_in_as

    with signed_in_as(app, user):
        page = FinancePage(user, period="all")
        assert page.totals["income"]["amount"] == 200000 and page.totals["expense"]["amount"] == 50000   # not the loan's
        assert page.money_in_total == 1200000 and page.money_out_total == 350000
        assert page.net_cash_flow == 850000                                            # cash still counts it all
        assert page.tab_total("financing") == {"amount": 700000, "count": 2}
        assert page.count_by_kind["financing"] == 2 and page.count_by_kind["all"] == 4
        assert len(FinancePage(user, period="all", kind="financing").listed_transactions) == 2
    assert profit_summary(user.business_id)["net"] == 200000 - 50000                 # loans: not profit
    html = client.get("/kigaliretail/finance/?period=all").get_data(as_text=True)
    assert "Owner &amp; loans" in html and "badge-teal" in html
