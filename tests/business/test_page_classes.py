"""The page classes (sales/page.py, finance/page.py, stock/page.py, manufacture/page.py): each page's figures are
worked out once, and the website and the Windows app show exactly the same numbers."""
from tests.conftest import general
from contextlib import contextmanager
from datetime import date

from flask_login import login_user

from app.models import Role
from app.routes.business.finance.page import FinancePage
from app.routes.business.manufacture.page import RecipeCost
from app.routes.business.sales.page import SalesPage, clean_search_text
from app.routes.business.stock.page import StockPage
from tests.business.test_sales import add_product
from tests.test_api import api_sign_in, get
from tests.test_api_pages import post

TODAY = date.today().isoformat()


@contextmanager
def signed_in_as(app, user):
    """The page classes read the signed-in person's business, as on a real page."""
    with app.test_request_context():
        login_user(user)
        yield


def sell(client, token, product, quantity, price, customer="Jean Habimana"):
    from app.extensions import db
    from app.models import Partner

    buyer = Partner.query.filter_by(name=customer).first()
    if buyer is None:
        buyer = Partner(business_id=product.business_id, name=customer, kind="Customer")
        db.session.add(buyer)
        db.session.commit()
    res = post(client, "/sales", token, {"partner_id": str(buyer.id), "date": TODAY, "notes": "Cash",
                                         "lines": [{"product_id": product.id, "quantity": quantity, "unit_price": price}]})
    assert res.status_code == 200, res.get_json()


def test_search_text_is_trimmed_and_kept_short():
    assert clean_search_text("  One Transport LTD  ") == "One Transport LTD"
    assert clean_search_text(None) == "" and len(clean_search_text("x" * 500)) == 80


def test_the_sales_page_is_the_same_on_the_website_and_in_the_app(app, client, make_user):
    user = make_user()
    rice = add_product(user)
    token = api_sign_in(client)
    sell(client, token, rice, 2, 46000)
    sell(client, token, rice, 1, 46001, customer="One Transport LTD")
    with signed_in_as(app, user):
        page = SalesPage(user)
        assert (page.month_total, page.month_orders) == (138001, 2)
        assert page.average_sale == 69001                                   # 69,000.5 → halves up
        assert page.change_percent is None                                  # nothing last month to compare with
        assert page.top_customers[0] == ("Jean Habimana", 92000)
        assert [s.customer_name for s in page.listed_sales] == ["One Transport LTD", "Jean Habimana"]
        assert [s.customer_name for s in SalesPage(user, search_text="transport").listed_sales] == ["One Transport LTD"]
        assert SalesPage(user, price_filter="sideways").price_filter is None
        figures = {"month_total": page.month_total, "month_orders": page.month_orders, "average": page.average_sale,
                   "change": page.change_percent, "compare_label": page.compared_days_label}
    shown = get(client, "/sales", token).get_json()["kpis"]
    assert {k: shown[k] for k in figures} == figures                       # (whole francs: no cents to convert)


def test_only_administrators_filter_sales_by_price(app, make_user):
    make_user()
    staff = make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    with signed_in_as(app, staff):
        assert SalesPage(staff, price_filter="under").price_filter is None


def test_the_finance_page_is_the_same_on_the_website_and_in_the_app(app, client, make_user):
    user = make_user()
    token = api_sign_in(client)
    for kind, amount, category in (("expense", 15000, "Transport & fuel"), ("expense", 2500, "Transport & fuel"),
                                   ("expense", 4000, "Rent & utilities"), ("income", 5000, "Service fees")):
        res = post(client, f"/finance/{kind}", token, {"amount": amount, "date": TODAY, "category": category,
                                                       "description": "Jean Habimana"})
        assert res.status_code == 200, res.get_json()
    with signed_in_as(app, user):
        page = FinancePage(user, kind="nonsense")
        assert page.kind == "all"
        assert page.totals["expense"] == {"amount": 21500, "count": 3} and page.totals["income"]["amount"] == 5000
        assert page.net_cash_flow == 5000 - 21500
        assert page.count_by_kind == {"all": 4, "sale": 0, "income": 1, "expense": 3, "stock": 0, "property": 0, "financing": 0,
                                       "refund": 0, "salary": 0, "depreciation": 0}
        assert page.money_out == [("Transport & fuel", 17500), ("Rent & utilities", 4000)]           # largest first
        assert len(FinancePage(user, kind="expense").listed_transactions) == 3
        assert page.loss_we_can_afford is not None                                           # administrators
        net, counts = page.net_cash_flow, page.count_by_kind
    shown = get(client, "/finance", token).get_json()
    assert shown["kpis"]["net"] == net and shown["kpis"]["expense"] == 21500
    assert {k["key"]: k["count"] for k in shown["kinds"]} == counts
    assert shown["money_out"][0] == {"name": "Transport & fuel", "amount": 17500}


def test_the_stock_page_is_the_same_on_the_website_and_in_the_app(app, client, make_user):
    user = make_user()
    add_product(user, qty=5, min_level=10, cost=38000)                    # low
    token = api_sign_in(client)
    res = post(client, "/stock/buy", token, {"mode": "new", "product_type": general(), "name": "Cement 50kg", "quantity": 20, "unit_cost": 9000,
                                            "date": TODAY, "notes": "Bought from One Transport LTD"})
    assert res.status_code == 200, res.get_json()
    with signed_in_as(app, user):
        page = StockPage(user)
        assert page.stock_value == 5 * 38000 + 20 * 9000
        assert [p.name for p in page.low_products] == ["Rice 50kg"]
        assert page.last_purchase_date == date.today()
        assert ("Cement 50kg", 20) in [(p.name, n) for p, _, n in page.waiting_in_bulk]   # bought: waits in Bulk H/W
        where, found = page.locations_matching("  BULK  ")
        assert where == "BULK" and found and found[0][0].is_bulk
        value, low = page.stock_value, len(page.low_products)
    shown = get(client, "/stock", token).get_json()["kpis"]
    assert shown["value"] == value and shown["low"] == low and shown["last_purchase"] == TODAY


def test_staff_cannot_delete_products(app, make_user):
    make_user()
    staff = make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    add_product(staff)
    with signed_in_as(app, staff):
        assert StockPage(staff).deletable_product_ids == set()


def test_a_recipes_kept_share_rounds_halves_up_and_needs_a_price():
    assert RecipeCost(batch_cost=33000, item_cost=165, selling_price=300).kept_percent == 45
    assert RecipeCost(batch_cost=35000, item_cost=175, selling_price=200).kept_percent == 13      # 12.5 → 13
    assert RecipeCost(batch_cost=40000, item_cost=200, selling_price=150).kept_percent == -33     # sold at a loss
    assert RecipeCost(batch_cost=33000, item_cost=165, selling_price=0).kept_percent is None
