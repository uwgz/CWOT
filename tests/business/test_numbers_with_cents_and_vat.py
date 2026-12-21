"""One business in dollars (cents), registered for VAT, that makes bread and sells it on credit: every number worked
out by hand, then read from Finance, Reports and the Dashboard. (The RWF case is test_numbers_agree.py.)"""
from tests.conftest import general
from datetime import date

from flask_login import login_user

from app.extensions import db
from app.models import Business, Product, ProductionRun, Sale, Transaction
from app.routes.business.dashboard.services import dashboard_data
from app.routes.business.finance.page import FinancePage
from app.routes.business.finance.profit import profit_summary
from app.routes.business.reports.data import build
from tests.business.test_decimals import dollars
from app.routes.business.stock.make_steps import ASKED_KINDS
from tests.business.test_manufacturing import B, product, switch
from tests.business.test_numbers_agree import the_line
from tests.business.test_pending_sales import order, partner, pay
from tests.business.test_stock import purchase
from werkzeug.datastructures import MultiDict


def test_cents_vat_a_made_product_and_a_part_paid_order_agree_everywhere(app, client, make_user, sign_in):
    user = make_user()
    dollars(user)
    sign_in()
    client.post(B + "/settings/receipts", data={"country": "RW", "vat_registered": "1", "receipt_footer": ""})  # VAT 18%
    client.post(B + "/stock/buy", data=purchase(name="Flour", quantity="10", unit_cost="1.25"))    # 12.50
    client.post(B + "/stock/buy", data=purchase(name="Sugar", quantity="3", unit_cost="0.99"))     # 2.97
    switch(client)
    recipe = MultiDict({"mode": "new", "product_type": general(), "name": "Bread", "makes": "7", "note": "Bake 35 minutes"})
    for name, qty in (("Flour", 2), ("Sugar", 1)):
        recipe.add("input_product", str(product(name).id))
        recipe.add("input_qty", str(qty))
    assert client.post(B + "/manufacture/recipe", data=recipe).status_code == 302

    # Make one batch, step by step: materials, extra costs (labour 1.10, firewood 0.35), 7 made and 1 spoiled, 2.95
    url = f"{B}/manufacture/make/{product('Bread').sku}/"
    one = MultiDict({"batches": "1"})
    for name, qty in (("Flour", 2), ("Sugar", 1)):
        one.add("input_product", str(product(name).id))
        one.add("input_qty", str(qty))
    costs = MultiDict()
    for kind in ASKED_KINDS:
        costs.add("cost_kind", kind)
        costs.add("cost_amount", {"Labour": "1.10", "Fuel": "0.35"}.get(kind, "0"))
    steps = [one, costs, {"made": "7", "spoiled": "1", "occurred_on": date.today().isoformat()},
             {"profit_pct": "10", "price": "2.95"}, {"note": "Morning batch"}]
    for n, form in enumerate(steps, 1):
        assert client.post(url + str(n), data=form).status_code == 302, n
    run = ProductionRun.query.one()
    # by hand: materials 2 × 1.25 + 1 × 0.99 = 3.49; + 1.45 extra = 4.94 for 6 good loaves → 0.8233… = 0.82 each
    assert (run.inputs_cost, run.labour_cost + run.other_cost, run.total_cost, run.good, run.unit_cost) == (349, 145, 494, 6, 82)
    bread = product("Bread")
    assert bread.made and bread.quantity == 6 and bread.stock_value == 494 and bread.selling_price == 295

    # A known customer takes 3 loaves (8.85, of which VAT 18% inside: 8.85 × 18 / 118 = 1.35), pays 7.00 now
    huye = partner(user)
    assert order(client, bread, huye, price="2.95", qty=3, paid_now="7.00").status_code == 302
    sale = Sale.query.one()
    assert (sale.total, sale.tax_total, sale.pending) == (885, 135, 185)          # still owed: 1.85 (under 25%)

    # by hand
    sales, cogs = 885, 247                         # 3 of the 6 loaves: 4.94 × 3 / 6 = 2.47
    gross = net = sales - cogs                     # 6.38: the firewood and labour are in the bread, not running costs
    money_in = 700                                 # cash: only what was paid
    money_out = 1250 + 297 + 145                   # flour, sugar, the run's labour and firewood
    pl = profit_summary(user.business_id)
    assert (pl["sales"], pl["cogs"], pl["gross"], pl["net"]) == (sales, cogs, gross, net)
    with app.test_request_context():
        login_user(user)
        page = FinancePage(user, period="all")
        assert (page.money_in_total, page.money_out_total) == (money_in, money_out)
    business = db.session.get(Business, user.business_id)
    today = date.today()
    start, end = today.replace(day=1), date(today.year + (today.month == 12), today.month % 12 + 1, 1)
    sections = build("full", business, user, start, end, "This month").sections
    assert the_line(sections, "Profit and loss", "Net profit") == net
    assert the_line(sections, "Cash flow", "Total money in") == money_in
    d = dashboard_data(user.business_id, days=30)
    assert d["sales"] == sales and d["profit"] == net and d["income"] == money_in and d["money_out"] == money_out
    # everything bought is either sold (cost of goods sold) or still on the shelves, to the cent
    left = sum(p.stock_value for p in Product.query)                          # flour 10.00, sugar 1.98, bread 2.47
    assert left == 1000 + 198 + 247
    bought = sum(t.amount for t in Transaction.query.filter(Transaction.source.in_(("stock_movement", "production"))))
    assert bought == money_out == cogs + left

