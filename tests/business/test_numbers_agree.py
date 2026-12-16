"""One business, worked out by hand, and every page that shows its numbers: Finance (profit and cash), Reports (profit
and loss, cash flow), the Dashboard and AI suggests must all say the same — with stock bought typed as Stock (cost of
goods sold when it sells), never as an expense."""
from datetime import date

from app.models import Business, Product, Transaction
from app.routes.business.dashboard.services import dashboard_data
from app.routes.business.finance.profit import profit_summary
from app.routes.business.reports.data import build
from tests.business.test_finance import add_employee, money, salary
from tests.business.test_returns import give_back, sell
from tests.business.test_stock import purchase

B = "/kigaliretail"


def the_line(sections, title, starts):
    section = next(s for s in sections if s.title == title)
    for r in section.rows:
        cells = r["cells"] if isinstance(r, dict) else r
        if str(cells[0]).strip().startswith(starts):
            return cells[1]
    raise AssertionError(f"{starts} not in {title}")


def test_every_page_gives_the_same_numbers(app, client, make_user, sign_in):
    user = make_user()
    marie = add_employee(user)
    sign_in()
    client.post(f"{B}/stock/buy", data=purchase(quantity="10", unit_cost="40000"))          # 400,000
    rice = Product.query.one()
    client.post(f"{B}/stock/buy", data=purchase(mode="refill", product_id=str(rice.id), name="",
                                                quantity="10", unit_cost="46000"))           # 460,000: average 43,000
    sale = sell(client, rice, qty=5, price=60000)                                            # 300,000, cost 215,000
    give_back(client, sale, 1)                                                               # 60,000 back, cost 43,000
    client.post(f"{B}/finance/expense", data=money("expense", amount="50000"))               # rent
    client.post(f"{B}/finance/income", data=money("income", amount="20000", category="Service fees", party="Client"))
    client.post(f"{B}/finance/salary", data=salary(marie))                                   # 350,000 + 20,000 bonus

    stock_rows = Transaction.query.filter_by(category="Stock purchases").all()
    assert [t.kind for t in stock_rows] == ["stock", "stock"]                               # never an expense

    # by hand
    sales, returns, cogs = 300000 - 60000, 60000, 5 * 43000 - 43000
    gross = sales - cogs                                                                     # 68,000
    net = gross + 20000 - 50000 - 370000                                                     # −332,000
    money_in = 300000 + 20000
    money_out = 400000 + 460000 + 60000 + 50000 + 370000
    # Finance
    pl = profit_summary(user.business_id)
    assert (pl["sales"], pl["returns"], pl["cogs"], pl["gross"]) == (sales, returns, cogs, gross)
    assert (pl["other_income_total"], pl["running_total"], pl["salaries"], pl["net"]) == (20000, 50000, 370000, net)
    from flask_login import login_user

    from app.routes.business.finance.page import FinancePage

    with app.test_request_context():
        login_user(user)
        page = FinancePage(user, period="all")
        assert (page.money_in_total, page.money_out_total, page.net_cash_flow) == (money_in, money_out, money_in - money_out)
        assert page.tab_total("expense")["amount"] == 50000                       # rent only: stock has its own tab
        assert page.tab_total("stock")["amount"] == 860000
    # Reports
    business = db_business(user)
    today = date.today()
    start, end = today.replace(day=1), date(today.year + (today.month == 12), today.month % 12 + 1, 1)
    sections = build("full", business, user, start, end, "This month").sections
    assert the_line(sections, "Profit and loss", "Sales after returns") == sales
    assert the_line(sections, "Profit and loss", "Cost of goods sold") == -cogs
    assert the_line(sections, "Profit and loss", "Gross profit") == gross
    assert the_line(sections, "Profit and loss", "Net profit") == net
    assert the_line(sections, "Cash flow", "Total money in") == money_in
    assert the_line(sections, "Cash flow", "Total money out") == -money_out
    assert the_line(sections, "Cash flow", "Net cash flow") == money_in - money_out
    # Dashboard (this month)
    d = dashboard_data(user.business_id, days=30)
    assert d["sales"] == sales and d["profit"] == net and d["gross"] == gross
    assert d["income"] == money_in and d["money_out"] == money_out and d["net"] == money_in - money_out
    # AI suggests: its own sums against the Finance page's
    from app.insights.business_analysis import BusinessAnalysis

    checks = BusinessAnalysis.from_database(business).check_against_finance(user.business_id)
    assert all(same for _, _, _, same in checks), checks


def db_business(user):
    from app.extensions import db

    return db.session.get(Business, user.business_id)
