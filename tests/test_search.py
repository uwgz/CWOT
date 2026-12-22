"""Searching (app/utils/search.py): every word in any order; nothing exact, typos forgiven; and Buy stock's "Is it
already in stock?" for a new name like an existing product's."""
from datetime import date

from app.extensions import db
from app.models import Partner, Product
from app.utils import search
from tests.business.test_stock import purchase
from tests.conftest import general
from tests.test_api import api_sign_in
from tests.test_api_pages import post

BUY = "/kigaliretail/stock/buy"


class P:
    def __init__(self, name):
        self.name = name


def test_trigrams_as_postgresql_measures_them():
    assert search.plain("Cément 50 KG, 79,350") == "cement 50kg 79350"
    assert search.similarity("cement", "cement") == 1.0 and search.similarity("rice", "sugar") == 0.0
    assert search.word_similarity("cemnt", "Cement 50kg") >= search.CLOSE_WORD
    assert search.word_similarity("sugar", "Rice 50kg") < search.CLOSE_WORD


def test_names_that_look_alike():
    stock = [P(n) for n in ("Cement 50kg", "Cement 25kg", "Black Glass", "Rice 50kg", "Paint brush 3in")]
    names = lambda typed: [p.name for _s, p in search.alike(typed, stock)]          # noqa: E731
    assert names("Cemnt 50kg") == ["Cement 50kg"]                                   # a typo; not the 25kg one
    assert names("Cement 50 kg")[0] == "Cement 50kg"                               # spaces and case don't count
    assert names("glass black") == ["Black Glass"]                                 # words in another order
    assert names("Blak glass") == ["Black Glass"]
    assert set(names("cement")) == {"Cement 50kg", "Cement 25kg"}                  # its words are in both
    assert names("Rice 25kg") == [] and names("Sugar 50kg") == [] and names("Sand") == []   # really new


def test_lists_forgive_typos_when_nothing_matches(client, make_user, sign_in):
    user = make_user()
    for name in ("Hotel Mille Collines", "Kigali Fresh Market"):
        db.session.add(Partner(business_id=user.business_id, name=name))
    db.session.commit()
    sign_in()
    exact = client.get("/kigaliretail/partners/?q=mille").get_data(as_text=True)
    assert "Hotel Mille Collines" in exact and "Kigali Fresh Market" not in exact and "Close matches" not in exact
    near = client.get("/kigaliretail/partners/?q=hotel+colines").get_data(as_text=True)
    assert "Hotel Mille Collines" in near and "Kigali Fresh Market" not in near and "Close matches" in near
    none = client.get("/kigaliretail/partners/?q=zzzz").get_data(as_text=True)
    assert "Hotel Mille Collines" not in none


def test_a_new_product_named_like_one_in_stock_asks_first(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(BUY, data=purchase(name="Cement 50kg", quantity="10", unit_cost="9000"))
    res = client.post(BUY, data=purchase(name="Cemnt 50 kg", quantity="5", unit_cost="9200"))
    page = res.get_data(as_text=True)
    assert res.status_code == 422 and "Is it already in stock?" in page and "Refill this one" in page
    assert Product.query.count() == 1                                              # nothing added yet
    client.post(BUY, data=purchase(name="Cemnt 50 kg", quantity="5", unit_cost="9200", checked_similar="1"))
    assert Product.query.count() == 2                                              # "I checked": added
    res = client.post(BUY, data=purchase(name="Sugar 25kg", quantity="5", unit_cost="1000"))
    assert res.status_code == 302 and Product.query.count() == 3                   # nothing like it: no question


def test_the_windows_app_asks_too(client, make_user):
    make_user()
    token = api_sign_in(client)
    body = {"mode": "new", "product_type": general(), "name": "Black Glass", "quantity": 4, "unit_cost": 5000,
            "date": date.today().isoformat(), "notes": "Cash"}
    assert post(client, "/stock/buy", token, body).get_json()["ok"]
    res = post(client, "/stock/buy", token, dict(body, name="Blak glass"))
    assert res.status_code == 409 and res.get_json()["error"] == "similar"
    assert [p["name"] for p in res.get_json()["similar"]] == ["Black Glass"]
    assert post(client, "/stock/buy", token, dict(body, name="Blak glass", checked_similar="1")).get_json()["ok"]
    assert Product.query.count() == 2
