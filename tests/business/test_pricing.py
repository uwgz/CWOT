"""Suggested selling prices: cost × (1 + transport %) × (1 + expenses % + keep %), rounded up to a tidy price."""
from app.extensions import db
from app.models import Business, Product
from app.routes.business.stock.pricing import expenses_percent, new_product_price, suggest, tidy
from tests.business.test_finance import money
from tests.business.test_sales import add_product, sale_data
from tests.business.test_stock import purchase


def test_the_formula_and_tidy_prices():
    # SimeRwa: 25,000 + 2% transport = 25,500; + 15% expenses + 10% keep = 31,875 → 31,900
    assert suggest(25000, "RWF", transport=2, expenses=15, keep=10) == 31900
    assert suggest(25000, "RWF", keep=25) == 31250                       # the old "cost + 25%"
    assert tidy(46013, "RWF") == 46050 and tidy(463, "RWF") == 470 and tidy(7, "RWF") == 7
    assert tidy(1243, "USD") == 1250 and tidy(12345, "USD") == 12350 and tidy(99, "USD") == 99   # cents


def test_expenses_percent_comes_from_the_last_three_months(client, make_user, sign_in):
    user = make_user()
    assert expenses_percent(user.business_id) is None                     # nothing to go on yet
    rice = add_product(user, qty=100, price=46000, cost=40000)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 10, 46000)]))      # cost of goods sold: 400,000
    client.post("/kigaliretail/finance/expense", data=money("expense", amount="60000"))
    assert expenses_percent(user.business_id) == 15.0                     # 60,000 ÷ 400,000


def test_before_any_sale_purchases_are_the_base(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(quantity="10", unit_cost="20000"))          # 200,000 bought
    client.post("/kigaliretail/finance/expense", data=money("expense", amount="30000"))
    assert expenses_percent(user.business_id) == 15.0


def test_setting_a_price_remembers_the_percentages(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, cost=25000, price=31250)
    sign_in()
    page = client.get("/kigaliretail/stock/").data
    assert b'"cost": 25000' in page and b"Work out a price" in page      # the calculator gets the cost
    res = client.post(f"/kigaliretail/stock/{rice.ref}/price",
                      data={"selling_price": "32000", "transport_pct": "2", "expenses_pct": "15", "keep_pct": "10"})
    assert res.status_code == 302
    business = db.session.get(Business, user.business_id)
    assert db.session.get(Product, rice.id).selling_price == 32000        # what was typed, not the suggestion
    assert business.price_transport_pct == 2 and business.price_keep_pct == 10
    # a price alone (no percentages) still works and keeps what was remembered
    client.post(f"/kigaliretail/stock/{rice.ref}/price", data={"selling_price": "33000"})
    assert db.session.get(Product, rice.id).selling_price == 33000 and db.session.get(Business, user.business_id).price_keep_pct == 10


def test_new_products_use_the_remembered_percentages(client, make_user, sign_in):
    user = make_user()
    business = db.session.get(Business, user.business_id)
    assert new_product_price(business, 25000) == 31250                    # nothing chosen yet: cost + 25%
    business.price_transport_pct, business.price_keep_pct = 2, 10
    db.session.commit()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(name="SimeRwa", quantity="10", unit_cost="25000"))
    # 25,000 + 2% = 25,500; expenses so far: none recorded besides this purchase → 0%; + 10% keep = 28,050
    assert Product.query.filter_by(name="SimeRwa").one().selling_price == 28050
