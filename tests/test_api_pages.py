"""The desktop app's Sales, Stock and Finance pages: the website's figures and rules, as JSON."""
from tests.conftest import general
from datetime import date

from flask import g

from app.models import Product, Role, Sale, StockMovement, Transaction
from tests.business.test_pending_sales import partner
from tests.business.test_sales import add_product
from tests.test_api import API, api_sign_in, auth, get


def post(client, path, token, body):
    g.pop("_login_user", None)
    return client.post(API + path, headers=auth(token), json=body)


def test_record_a_sale_and_see_it_in_the_list(client, make_user):
    user = make_user()
    rice = add_product(user)
    token = api_sign_in(client)
    today = date.today().isoformat()
    fresh = partner(user, "Kigali Fresh Ltd")
    sale = {"partner_id": str(fresh.id), "date": today, "notes": "Paid by MoMo",
            "lines": [{"product_id": rice.id, "quantity": 2, "unit_price": 46000}]}
    res = post(client, "/sales", token, sale)
    assert res.status_code == 200, res.get_json()
    assert res.get_json()["number"] and "92,000" in res.get_json()["message"]
    assert Sale.query.one().total == 92000 and Product.query.one().quantity == 48

    data = get(client, "/sales", token).get_json()
    assert data["kpis"]["month_orders"] == 1 and data["kpis"]["month_total"] == 92000
    row = data["sales"][0]
    assert row["customer"] == "Kigali Fresh Ltd" and row["items"] == "Rice 50kg × 2" and row["total"] == 92000
    assert data["products"][0]["name"] == "Rice 50kg" and data["top_customers"][0]["amount"] == 92000


def test_the_sale_rules_are_the_websites(client, make_user):
    user = make_user()
    rice = add_product(user)
    token = api_sign_in(client)
    base = {"partner_id": "", "date": date.today().isoformat(), "notes": "Cash",
            "lines": [{"product_id": rice.id, "quantity": 1, "unit_price": 46000}]}
    res = post(client, "/sales", token, dict(base, notes=""))
    assert res.status_code == 422 and "notes" in res.get_json()["fields"]                  # a note is needed
    res = post(client, "/sales", token, dict(base, lines=[{"product_id": rice.id, "quantity": 999, "unit_price": 1}]))
    assert res.status_code == 422                                                         # not that many in stock
    assert Sale.query.count() == 0

    huye = partner(user)
    res = post(client, "/sales", token, dict(base, partner_id=str(huye.id), paid_now=30000))   # 16,000 left: too much
    assert res.status_code == 422 and "41,000" in res.get_json()["fields"]["paid_now"]
    res = post(client, "/sales", token, dict(base, partner_id=str(huye.id), paid_now=41000))   # a known customer: 5,000 later
    assert res.status_code == 200
    data = get(client, "/sales", token).get_json()
    assert data["pending"][0]["pending"] == 5000
    assert data["partners"][0]["owes"] == 5000 and data["credit"] == {"share": 25, "most": 5000}
    ref = data["pending"][0]["ref"]
    res = post(client, f"/sales/{ref}/payment", token, {"amount": 5000, "date": date.today().isoformat(), "note": "MoMo"})
    assert res.status_code == 200 and "paid in full" in res.get_json()["message"]
    assert get(client, "/sales", token).get_json()["pending"] == []


def test_stock_page_and_buying(client, make_user):
    user = make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    add_product(user, qty=5, min_level=10)
    token = api_sign_in(client)
    data = get(client, "/stock", token).get_json()
    assert data["kpis"]["items"] == 1 and data["kpis"]["low"] == 1 and data["products"][0]["low"] is True
    res = post(client, "/stock/buy", token, {"mode": "new", "product_type": general(), "name": "Cement 50kg", "quantity": 20, "unit_cost": 9000,
                                            "date": date.today().isoformat(), "notes": "Bought from Cimerwa"})
    assert res.status_code == 200, res.get_json()
    data = get(client, "/stock", token).get_json()
    assert data["kpis"]["items"] == 2
    assert any(w["name"] == "Cement 50kg" and w["quantity"] == 20 for w in data["waiting"])     # waiting in Bulk H/W
    assert data["purchases"][0]["name"] == "Cement 50kg" and data["purchases"][0]["total"] == 180000
    assert StockMovement.query.filter_by(kind="purchase").count() == 1
    res = post(client, "/stock/buy", token, {"mode": "new", "product_type": general(), "name": "Sand", "quantity": 1, "unit_cost": 100,
                                            "date": date.today().isoformat(), "notes": ""})
    assert res.status_code == 422 and "notes" in res.get_json()["fields"]

    staff = api_sign_in(client, "kevin.n")
    assert get(client, "/stock", staff).status_code == 200                                  # staff can look …
    assert post(client, "/stock/buy", staff, {"mode": "new", "product_type": general(), "name": "X", "quantity": 1, "unit_cost": 1,
                                              "date": date.today().isoformat(), "notes": "x"}).status_code == 403   # … not buy


def test_finance_for_administrators(client, make_user):
    make_user()
    make_user(username="eric.n", role=Role.MANAGER, name="Eric N")
    token = api_sign_in(client)
    res = post(client, "/finance/expense", token, {"amount": 15000, "date": date.today().isoformat(),
                                                   "category": "Transport & fuel", "description": "Moto to the market"})
    assert res.status_code == 200, res.get_json()
    res = post(client, "/finance/income", token, {"amount": 5000, "date": date.today().isoformat(),
                                                  "category": "Service fees", "description": "Delivery"})
    assert res.status_code == 200
    assert post(client, "/finance/expense", token, {"amount": 1, "date": date.today().isoformat(),
                                                    "category": "Stock purchases", "description": "x"}).status_code == 422
    data = get(client, "/finance", token).get_json()
    assert data["kpis"]["income"] == 5000 and data["kpis"]["expense"] == 15000 and data["kpis"]["net"] == -10000
    assert {"name": "Transport & fuel", "amount": 15000} in data["money_out"]
    assert len(data["transactions"]) == 2 and Transaction.query.count() == 2
    assert {k["key"] for k in data["kinds"]} == {"all", "sale", "income", "expense", "stock", "property", "financing", "refund",
                                                  "salary", "depreciation"}
    only = get(client, "/finance?kind=income", token).get_json()
    assert [t["kind"] for t in only["transactions"]] == ["income"]
    manager = api_sign_in(client, "eric.n")                                  # managers: see it, record expenses only
    seen = get(client, "/finance", manager)
    assert seen.status_code == 200 and seen.get_json()["admin"] is False
    assert post(client, "/finance/income", manager, {"amount": 5000, "date": date.today().isoformat(),
                                                     "category": "Service fees", "description": "Tip"}).status_code == 403
