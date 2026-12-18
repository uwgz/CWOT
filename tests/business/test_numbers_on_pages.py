import re, html
from flask import g
from app.models import Product
from tests.business.test_finance import add_employee, money, salary
from tests.business.test_returns import give_back, sell
from tests.business.test_stock import purchase
B = "/kigaliretail"

def text(client, path):
    g.pop("_login_user", None)
    r = client.get(path); body = r.get_data(as_text=True)
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", body, flags=re.S)
    return r.status_code, re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))

def test_the_pages_show_the_numbers_worked_out_by_hand(app, client, make_user, sign_in):
    user = make_user(); marie = add_employee(user); sign_in()
    client.post(f"{B}/stock/buy", data=purchase(quantity="10", unit_cost="40000"))
    rice = Product.query.one()
    client.post(f"{B}/stock/buy", data=purchase(mode="refill", product_id=str(rice.id), name="", quantity="10", unit_cost="46000"))
    sale = sell(client, rice, qty=5, price=60000)
    give_back(client, sale, 1)
    client.post(f"{B}/finance/expense", data=money("expense", amount="50000"))
    client.post(f"{B}/finance/income", data=money("income", amount="20000", category="Service fees", party="Client"))
    client.post(f"{B}/finance/salary", data=salary(marie))
    _, dash = text(client, B + "/dashboard/")
    for shown in ("Orders 240K RWF", "Profit −332K RWF", "Money in 320K RWF", "Money out 1.34M RWF", "Net cash flow −1.02M RWF",
                  "Paid 370,000"):
        assert shown in dash, shown
    _, stock = text(client, B + "/stock/?period=all")
    assert "Rice 50kg RICE" in stock and " 16 Bulk H/W 16 43,000 50,000 " in stock          # average cost, not the latest 46,000
    _, orders = text(client, B + "/sales/?period=all")
    assert "240,000 RWF" in orders and "300,000 1 returned" in orders
    _, fin = text(client, B + "/finance/?period=all")
    for shown in ("Sales 240,000", "Cost of goods sold 172,000", "Gross profit · 28.3% 68,000", "Other income 20,000",
                  "Salaries 370,000", "−332,000 RWF", "Stock purchases 860K", "Rice 50kg 4 240K 68K 28%"):
        assert shown in fin, shown
    from datetime import date
    from app.extensions import db
    from app.models import Business
    from app.routes.business.reports.data import build
    from tests.business.test_numbers_agree import the_line
    biz = db.session.get(Business, user.business_id)
    sections = build("stock", biz, user, date(2000, 1, 1), date(2100, 1, 1), "All time").sections
    rows = [r["cells"] if isinstance(r, dict) else r for s in sections for r in s.rows]
    assert any(c[1] == "Rice 50kg" and c[2:5] == [16, 43000, 688000] for c in rows), rows       # 16 × average 43,000


def test_profit_by_product_shows_ten_and_the_rest_behind_a_button(app, client, make_user, sign_in):
    from tests.business.test_sales import add_product

    user = make_user()
    sign_in()
    for i in range(12):
        sell(client, add_product(user, name=f"Item {i:02d}", qty=10, cost=1000, sku=f"ITEM{i:02d}"), qty=1, price=1500 + i)
    _, fin = text(client, B + "/finance/")
    assert "top 10 of 12" in fin and "Show all products (12)" in fin
    page = client.get(B + "/finance/").get_data(as_text=True)
    card = page.split("Profit by product", 1)[1].split("Show all products", 1)[0]
    hidden = page.split("Show all products", 1)[1].split("Money out by category", 1)[0]
    assert card.count("<tr data-tip") == 10 and hidden.count("<tr data-tip") == 12             # 10, then all 12
    assert "<details open" not in page                                                           # closed at first
