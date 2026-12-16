"""Cost of goods sold uses the weighted average cost of the stock, so purchases = COGS + stock left, always."""
from datetime import date, timedelta

from app.extensions import db
from app.models import Product, Sale, StockMovement, Transaction
from app.routes.business.finance.profit import profit_summary
from tests.business.test_finance import money
from tests.business.test_review import edit_purchase
from tests.business.test_sales import add_product, sale_data
from tests.business.test_stock import purchase

BUY = "/kigaliretail/stock/buy"


def rice():
    return Product.query.filter_by(name="Rice 50kg").one()


def bought(business_id):
    return sum(t.amount for t in Transaction.query.filter_by(business_id=business_id, source="stock_movement"))


def cogs(business_id):
    return sum(m.total_cost for m in StockMovement.query.filter_by(business_id=business_id, kind="sale"))


def two_purchases(client):
    client.post(BUY, data=purchase(quantity="10", unit_cost="100"))                       # 1,000
    client.post(BUY, data=purchase(mode="refill", product_id=str(rice().id), name="", quantity="10", unit_cost="120"))  # 1,200
    return rice()


def test_a_sale_costs_the_average_not_the_latest_price(client, make_user, sign_in):
    user = make_user()
    sign_in()
    p = two_purchases(client)
    assert p.unit_cost == 120 and p.stock_value == 2200 and p.average_cost == 110
    client.post("/kigaliretail/sales/new", data=sale_data([(p.id, 10, 150)]))
    p = rice()
    assert cogs(user.business_id) == 1100                     # 10 × 110, not 10 × 120
    assert p.stock_value == 1100 and p.quantity == 10
    assert bought(user.business_id) == cogs(user.business_id) + p.stock_value        # B = COGS + V
    assert profit_summary(user.business_id)["gross"] == 1500 - 1100


def test_rounding_never_loses_a_franc(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post(BUY, data=purchase(quantity="3", unit_cost="100"))
    client.post(BUY, data=purchase(mode="refill", product_id=str(rice().id), name="", quantity="4", unit_cost="101"))   # 704 for 7
    for _ in range(7):                                         # sell them one by one: 704 ÷ 7 isn't a whole number
        client.post("/kigaliretail/sales/new", data=sale_data([(rice().id, 1, 200)]))
    assert rice().quantity == 0 and rice().stock_value == 0
    assert cogs(user.business_id) == 704 == bought(user.business_id)


def test_correcting_a_purchase_recosts_the_sales_after_it(client, make_user, sign_in):
    user = make_user()
    sign_in()
    p = two_purchases(client)
    client.post("/kigaliretail/sales/new", data=sale_data([(p.id, 10, 150)]))
    first = StockMovement.query.filter_by(kind="purchase").order_by(StockMovement.id).first()
    client.post(f"/kigaliretail/stock/purchases/{first.id}/edit", data=edit_purchase(quantity="10", unit_cost="80"))
    # pool: 10 × 80 + 10 × 120 = 2,000 for 20 → the sale of 10 now costs 1,000
    assert cogs(user.business_id) == 1000 and rice().stock_value == 1000
    assert bought(user.business_id) == cogs(user.business_id) + rice().stock_value


def test_editing_or_deleting_a_sale_keeps_the_books_balanced(client, make_user, sign_in):
    user = make_user()
    sign_in()
    p = two_purchases(client)
    client.post("/kigaliretail/sales/new", data=sale_data([(p.id, 5, 150)]))
    sale = Sale.query.one()
    client.post(f"/kigaliretail/sales/{sale.ref}/edit", data=sale_data([(p.id, 8, 150)]))
    assert cogs(user.business_id) == 880 and rice().stock_value == 2200 - 880
    client.post(f"/kigaliretail/sales/{sale.ref}/delete")
    assert cogs(user.business_id) == 0 and rice().stock_value == 2200 and rice().quantity == 20


def test_back_dated_purchase_is_counted_in_date_order(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post(BUY, data=purchase(quantity="10", unit_cost="100"))
    client.post("/kigaliretail/sales/new", data=sale_data([(rice().id, 5, 150)]))
    assert cogs(user.business_id) == 500
    earlier = (date.today() - timedelta(days=3)).isoformat()      # forgot to record a purchase from 3 days ago
    client.post(BUY, data=purchase(mode="refill", product_id=str(rice().id), name="", quantity="10", unit_cost="130",
                                   purchased_on=earlier))
    # in date order the sale came after both purchases: average (1,000 + 1,300) ÷ 20 = 115
    assert cogs(user.business_id) == 575
    assert bought(user.business_id) == cogs(user.business_id) + rice().stock_value


def test_large_amounts(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post(BUY, data=purchase(quantity="1000", unit_cost="3500000"))     # 3.5 billion RWF: past 32-bit numbers
    assert bought(user.business_id) == 3_500_000_000 and rice().stock_value == 3_500_000_000


def test_stock_is_not_bought_in_finance(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/finance/expense", data=money("expense", category="Stock purchases"))
    assert res.status_code == 422 and Transaction.query.count() == 0
    assert client.post("/kigaliretail/finance/expense", data=money("expense", category="Loan interest")).status_code == 302
    assert profit_summary(Transaction.query.one().business_id)["running_total"] == 85000    # interest is a running cost
