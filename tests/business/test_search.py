"""Every search: each word typed must appear, in any order, letter case ignored, % and _ only letters; Orders also
look in the items sold, Purchases in who recorded them. And the Stock filters, Sell and the Product submenu."""
from app.extensions import db
from app.models import Product, ProductType, Sale
from tests.business.test_finance import money
from tests.business.test_returns import sell
from tests.business.test_stock import purchase

B = "/kigaliretail"


def setup(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post(B + "/stock/buy", data=purchase(name="Ibirahure Black", unit_cost="68000", notes="Initial investment"))
    client.post(B + "/settings/product-types", data={"name": "Food"})
    food = str(ProductType.query.filter_by(name="Food").one().id)
    client.post(B + "/stock/buy", data=purchase(name="Rice 50kg", unit_cost="38000", notes="Paid 100%_cash", product_type=food))
    return user


def test_purchases_any_order_any_case_and_literal_signs(client, make_user, sign_in):
    setup(client, make_user, sign_in)
    find = lambda q: client.get(B + "/stock/", query_string={"q": q}).get_data(as_text=True).split('id="purchases"')[1]
    assert "Initial investment" in find("black IBIRAHURE")                      # words in any order
    assert "Initial investment" not in find("black rice")                        # every word must match
    assert "Paid 100%_cash" in find("100%_c") and "Initial investment" not in find("100%_c")   # % and _ are letters
    assert "Initial investment" not in find("100%x")


def test_purchases_by_who_recorded_them(client, make_user, sign_in):
    user = setup(client, make_user, sign_in)
    first = user.full_name.split()[0]
    table = lambda q: client.get(B + "/stock/", query_string={"q": q}).get_data(as_text=True).split('id="purchases"')[1]
    page = table(first.lower())
    assert "Initial investment" in page and "Paid 100%_cash" in page
    assert "Initial investment" not in table("nobody")


def test_purchases_by_type(client, make_user, sign_in):
    setup(client, make_user, sign_in)
    food = ProductType.query.filter_by(name="Food").one()
    page = client.get(B + "/stock/", query_string={"type": food.id}).get_data(as_text=True)
    table = page.split('id="purchases"')[1]
    assert "Paid 100%_cash" in table and "Initial investment" not in table
    assert 'data-filter-type="stockItems"' in page and 'data-type="%d"' % food.id in page   # Your current stock: on the page


def test_orders_find_the_items_sold(client, make_user, sign_in):
    setup(client, make_user, sign_in)
    sell(client, Product.query.filter_by(name="Ibirahure Black").one(), qty=1, price=80000)
    number = db.session.query(Sale.txn_no).scalar()
    assert number in client.get(B + "/sales/", query_string={"q": "IBIRAHURE black"}).get_data(as_text=True)
    assert number not in client.get(B + "/sales/", query_string={"q": "cement"}).get_data(as_text=True)


def test_finance_words_in_any_order(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(B + "/finance/expense", data=money("expense", amount="5000", description="Fuel for the truck"))
    page = client.get(B + "/finance/", query_string={"q": "truck fuel"}).get_data(as_text=True)
    assert "Fuel for the truck" in page


def test_sell_and_the_product_submenu(client, make_user, sign_in):
    setup(client, make_user, sign_in)
    rice = Product.query.filter_by(name="Rice 50kg").one()
    page = client.get(B + "/stock/").get_data(as_text=True)
    assert f'href="/kigaliretail/sales/?sell={rice.id}"' in page                # ⋮ › Sell: a new order with it
    assert 'data-submenu="Product"' in page
    orders = client.get(B + f"/sales/?sell={rice.id}").get_data(as_text=True)
    assert "get('sell')" in orders                                               # the order pop-up picks it up
