"""Another business's signed-in person opens every address of the workspace with this business's ids and refs:
nothing of this business shows."""
import re
from flask import g
from app.extensions import db
from app.models import Product
from tests.business.test_returns import sell
from tests.business.test_stock import purchase
from tests.business.test_finance import add_employee, money, salary

def test_no_page_shows_another_business_records(app, client, make_user, sign_in):
    victim = make_user()                      # Kigali Retail, with data
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(name="Secretrice", quantity="10", unit_cost="40000"))
    p = Product.query.one()
    sell(client, p, qty=2, price=60000)
    client.post("/kigaliretail/finance/expense", data=money("expense", amount="50000", description="Secretrent"))
    marie = add_employee(victim)
    client.post("/kigaliretail/finance/salary", data=salary(marie))
    refs = set()
    for model in list(db.Model.registry._class_registry.values()):
        if hasattr(model, "__table__") and hasattr(model, "query"):
            try:
                for row in model.query.limit(50).all():
                    for attr in ("ref", "token", "code", "slug"):
                        v = getattr(row, attr, None)
                        if isinstance(v, str) and v: refs.add(v)
            except Exception:
                db.session.rollback()
    g.pop("_login_user", None)
    client.post("/kigaliretail/logout")
    attacker_client = app.test_client()
    make_user(business="Other Co", username="eric.m", name="Eric M")
    from tests.conftest import sign_in as _s
    c = attacker_client
    g.pop("_login_user", None)
    c.post("/firm/login", data={"business": "otherco"})
    c.post("/otherco/login/", data={"username": "eric.m", "password": "Secret123!"})
    from tests.conftest import enter_code
    enter_code(c, "/firm")
    g.pop("_login_user", None)
    assert c.get("/otherco/dashboard/").status_code == 200
    hits = []; n = 0
    for r in app.url_map.iter_rules():
        if "GET" not in r.methods or not r.rule.startswith("/<biz"): continue
        params = re.findall(r"<(?:\w+:)?(\w+)>", r.rule)[1:]
        if not params: continue
        for v in ["1", "2", "3"] + sorted(refs):
            url = re.sub(r"<(?:\w+:)?\w+>", v, re.sub(r"<biz:[^>]+>", "otherco", r.rule))
            g.pop("_login_user", None); n += 1
            try: res = c.get(url)
            except Exception as e: hits.append(f"EXC {url} {e!r}"[:160]); continue
            body = res.get_data(as_text=True)
            if res.status_code == 200 and any(x in body for x in ("Secretrice", "Secretrent", "Marie", "Kigali Retail", "Jody D")):
                hits.append(f"LEAK {url}")
    assert n > 150 and not hits, hits
