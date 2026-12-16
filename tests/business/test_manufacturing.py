"""Manufacturing (Settings → Manufacturing): recipes, Make, Make again, cancelling a run, the Production report.

The example all the way through: a bakery. Recipe: 1 batch makes 200 Bread — 25 Flour, 2 Sugar, 1 Yeast, 200 Bread bags.
One run, really used 26 Flour, 200 made, 8 spoiled, 2,000 of firewood:
inputs 20,800 + 3,000 + 6,000 + 4,000 = 33,800, + 2,000 = 35,800 for 192 good loaves → 186 a loaf.
"""
import json
import re
from datetime import date

from werkzeug.datastructures import MultiDict

from app.models import Business, Product, ProductionRun, Recipe, Role, StockMovement, Transaction
from app.routes.business.finance.profit import profit_summary
from tests.business.test_sales import sale_data
from tests.business.test_stock import purchase

B = "/kigaliretail"
BUY = B + "/stock/buy"



def messages_shown(response):
    """[(category, text)] the page pops up: they travel as JSON in <script id="flashes"> (layout.html), where an
    apostrophe is written \\u0027, so they are read the way the browser reads them."""
    found = re.search(r'<script type="application/json" id="flashes">(.*?)</script>', response.get_data(as_text=True), re.S)
    return [tuple(message) for message in json.loads(found.group(1))] if found else []

def product(name):
    return Product.query.filter_by(name=name).one()


def switch(client, on=True):
    return client.post(B + "/settings/manufacturing", data={"on": "1" if on else ""})


def bakery(client):
    """Inputs bought through Buy stock (so their costs are real purchases), Manufacturing switched on."""
    for name, qty, cost in (("Flour", 100, 800), ("Sugar", 10, 1500), ("Yeast", 5, 6000), ("Bread bags", 1000, 20)):
        assert client.post(BUY, data=purchase(name=name, quantity=str(qty), unit_cost=str(cost))).status_code == 302
    assert switch(client).status_code == 302


def recipe_data(lines, **fields):
    data = MultiDict({"mode": "new", "name": "Bread", "makes": "200", "note": "Bake 35 minutes at 200°"})
    for key, value in fields.items():
        data[key] = value
    for name, qty in lines:
        data.add("input_product", str(product(name).id))
        data.add("input_qty", str(qty))
    return data


BREAD = [("Flour", 25), ("Sugar", 2), ("Yeast", 1), ("Bread bags", 200)]


def write_recipe(client):
    assert client.post(B + "/manufacture/recipe", data=recipe_data(BREAD)).status_code == 302
    return Recipe.query.one()


def make_data(lines, **fields):
    data = MultiDict({"recipe": product("Bread").sku, "batches": "1", "made": "200", "spoiled": "8", "other_cost": "2000",
                      "other_note": "firewood", "occurred_on": date.today().isoformat(), "note": "Morning batch"})
    for key, value in fields.items():
        data[key] = value
    for name, qty in lines:
        data.add("input_product", str(product(name).id))
        data.add("input_qty", str(qty))
    return data


USED = [("Flour", 26), ("Sugar", 2), ("Yeast", 1), ("Bread bags", 200)]


def test_off_by_default_nothing_shows_and_the_addresses_are_404(client, make_user, sign_in):
    make_user()
    sign_in()
    assert Business.query.one().manufacturing is None
    page = client.get(B + "/stock/").data
    assert b"recipeModal" not in page and b"makeModal" not in page and b'id="recipes"' not in page
    assert client.post(B + "/manufacture/recipe", data={}).status_code == 404
    assert client.post(B + "/manufacture/make", data={}).status_code == 404
    assert client.get(B + "/manufacture/").status_code == 404
    assert b"/manufacture/" not in client.get(B + "/stock/").data                  # not in the sidebar either


def test_only_administrators_switch_it_and_it_shows_everywhere(client, make_user, sign_in):
    make_user()
    make_user(username="mary.m", role=Role.MANAGER, name="Mary M")
    sign_in(username="mary.m")
    assert switch(client).status_code == 403
    client.post("/firm/logout")
    sign_in()
    assert b'id="manufacturing"' in client.get(B + "/settings/").data
    switch(client)
    assert Business.query.one().manufacturing is True
    stock = client.get(B + "/stock/").data
    assert b"/manufacture/" in stock and b'id="recipes"' not in stock          # in the sidebar; Stock stays as it is
    assert b'id="recipes"' in client.get(B + "/manufacture/").data
    switch(client, on=False)
    assert Business.query.one().manufacturing is False
    assert b"/manufacture/" not in client.get(B + "/stock/").data
    assert client.get(B + "/manufacture/").status_code == 404


def test_a_recipe_creates_the_product_it_makes_with_nothing_in_stock(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    recipe = write_recipe(client)
    bread = product("Bread")
    assert recipe.product_id == bread.id and recipe.makes == 200 and bread.quantity == 0 and bread.unit == "QoP"
    assert [(i.product.name, i.quantity) for i in recipe.inputs] == BREAD
    assert StockMovement.query.filter_by(product_id=bread.id).count() == 0          # nothing bought, nothing made yet
    page = client.get(B + "/manufacture/").data.decode()
    assert "One batch makes" in page and "200 QoP" in page and "33,000" in page    # 20,000 + 3,000 + 6,000 + 4,000


def test_recipe_mistakes_are_explained(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    res = client.post(B + "/manufacture/recipe", data=recipe_data([]))
    assert res.status_code == 422 and b"Add at least one input" in res.data
    res = client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, makes="0"))
    assert res.status_code == 422 and b"How many does one batch make" in res.data
    res = client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, name="Flour"))      # already a product
    assert res.status_code == 422 and Recipe.query.count() == 0
    res = client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, note=""))           # the website needs a note
    assert res.status_code == 422 and b"Write a note" in res.data and Recipe.query.count() == 0


def test_making_needs_other_costs_and_a_note(client, make_user, sign_in):
    """Other costs: 0 is fine, empty is not; some other costs need what they were; and a note."""
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    for fields, words in (({"other_cost": ""}, b"type 0 if there were none"),
                          ({"other_cost": "500", "other_note": ""}, b"say what they were"),
                          ({"note": ""}, b"Write a note about this run")):
        res = client.post(B + "/manufacture/make", data=make_data(USED, **fields))
        assert res.status_code == 422 and words in res.data and ProductionRun.query.count() == 0
    assert client.post(B + "/manufacture/make", data=make_data(USED, other_cost="0", other_note="")).status_code == 302


def test_make_moves_stock_and_costs_the_bread_at_what_it_really_took(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    assert client.post(B + "/manufacture/make", data=make_data(USED)).status_code == 302
    run = ProductionRun.query.one()
    assert run.txn_no == "MK-01" and run.good == 192
    assert run.inputs_cost == 33_800 and run.other_cost == 2_000 and run.total_cost == 35_800 and run.unit_cost == 186
    assert product("Flour").quantity == 74 and product("Sugar").quantity == 8 and product("Bread bags").quantity == 800
    bread = product("Bread")
    assert bread.quantity == 192 and bread.stock_value == 35_800 and bread.unit_cost == 186
    kinds = {(m.product.name, m.kind, m.quantity, m.txn_no) for m in StockMovement.query.filter(StockMovement.production_id == run.id)}
    assert ("Flour", "used", -26, "MK-01") in kinds and ("Bread", "made", 192, "MK-01") in kinds
    # the recipe's amounts are kept next to what was really used (the report's "planned")
    assert {u.product.name: (u.planned, u.quantity) for u in run.used}["Flour"] == (25, 26)
    # the firewood: money out, recorded in Finance with the run's number …
    tx = Transaction.query.filter_by(source="production").one()
    assert tx.amount == 2_000 and tx.category == "Production costs" and tx.txn_no == "MK-01"
    # … but not a running cost: it is part of the bread's cost, counted when the bread is sold
    assert dict(profit_summary(run.business_id)["running"]).get("Production costs") is None


def test_selling_the_bread_costs_what_it_was_made_for(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post(B + "/manufacture/make", data=make_data(USED))
    bread = product("Bread")
    assert client.post(B + "/sales/new", data=sale_data([(bread.id, 96, 300)])).status_code == 302
    sold = StockMovement.query.filter_by(product_id=bread.id, kind="sale").one()
    assert sold.total_cost == 17_900                                               # half of 35,800
    p = profit_summary(bread.business_id)
    assert p["sales"] == 28_800 and p["cogs"] == 17_900 and p["gross"] == 10_900
    # what was bought = cost of goods sold + every stock left (the inputs left, and the bread left)
    left = sum(x.stock_value for x in Product.query)
    bought = sum(t.amount for t in Transaction.query.filter(Transaction.source.in_(("stock_movement", "production"))))
    assert bought == p["cogs"] + left


def test_not_enough_in_stock_changes_nothing(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    res = client.post(B + "/manufacture/make", data=make_data([("Flour", 250), ("Sugar", 2)], batches="10", made="2000"))
    assert res.status_code == 422 and b"Not enough in stock" in res.data and b"Flour: 100 in stock, 250 needed" in res.data
    assert ProductionRun.query.count() == 0 and product("Flour").quantity == 100 and product("Bread").quantity == 0


def test_spoiled_must_leave_some_good_ones(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    res = client.post(B + "/manufacture/make", data=make_data(USED, spoiled="200"))
    assert res.status_code == 422 and ProductionRun.query.count() == 0


def test_make_again_is_a_new_run_with_its_own_number(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post(B + "/manufacture/make", data=make_data(USED))
    page = client.get(B + "/manufacture/").data.decode()
    assert "data-make-again" in page and "Make again, like MK-01" in page
    # the second time: a little less flour, nothing spoiled, no firewood
    client.post(B + "/manufacture/make", data=make_data([("Flour", 25), ("Sugar", 2), ("Yeast", 1), ("Bread bags", 200)],
                                                  spoiled="0", other_cost="0", other_note=""))
    runs = ProductionRun.query.order_by(ProductionRun.id).all()
    assert [r.txn_no for r in runs] == ["MK-01", "MK-02"]
    assert runs[1].total_cost == 33_000 and runs[1].unit_cost == 165
    assert product("Bread").quantity == 392 and Transaction.query.filter_by(source="production").count() == 1


def test_cancel_gives_everything_back_and_keeps_the_run(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post(B + "/manufacture/make", data=make_data(USED))
    assert client.post(B + "/manufacture/cancel", data={"run": "MK-01"}).status_code == 302
    run = ProductionRun.query.one()
    assert run.cancelled_at is not None
    assert product("Flour").quantity == 100 and product("Bread").quantity == 0 and product("Flour").stock_value == 80_000
    assert StockMovement.query.filter(StockMovement.production_id == run.id).count() == 0
    assert Transaction.query.filter_by(source="production").count() == 0
    res = client.post(B + "/manufacture/cancel", data={"run": "MK-01"}, follow_redirects=True)
    assert b"already cancelled" in res.data
    # the next run still gets a new number (numbers never come back)
    client.post(B + "/manufacture/make", data=make_data(USED))
    assert ProductionRun.query.filter(ProductionRun.cancelled_at.is_(None)).one().txn_no == "MK-02"


def test_a_run_whose_bread_was_sold_cannot_be_cancelled(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post(B + "/manufacture/make", data=make_data(USED))
    client.post(B + "/sales/new", data=sale_data([(product("Bread").id, 10, 300)]))
    res = client.post(B + "/manufacture/cancel", data={"run": "MK-01"}, follow_redirects=True)
    assert any("can't be cancelled" in text for _, text in messages_shown(res))
    assert ProductionRun.query.one().cancelled_at is None and product("Bread").quantity == 182


def test_who_may_do_what(client, make_user, sign_in):
    make_user()
    make_user(username="mary.m", role=Role.MANAGER, name="Mary M")
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post("/firm/logout")
    sign_in(username="mary.m")                       # managers: recipes, make, cancel — not delete a run
    assert client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, name="Cake")).status_code == 302
    assert client.post(B + "/manufacture/make", data=make_data(USED)).status_code == 302
    assert client.post(B + "/manufacture/cancel", data={"run": "MK-01"}).status_code == 302
    assert client.post(B + "/manufacture/delete", data={"run": "MK-01"}).status_code == 403
    client.post("/firm/logout")
    sign_in(username="kevin.n")                      # staff see stock, nothing more
    assert client.post(B + "/manufacture/make", data=make_data(USED)).status_code == 403
    assert client.get(B + "/manufacture/").status_code == 403                    # the page is for managers and up


def test_the_production_report(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post(B + "/manufacture/make", data=make_data(USED))
    page = client.get(B + "/manufacture/").data.decode()
    assert "MK-01" in page and "Bread" in page and "186" in page
    assert "+1" in page and "(+4.0%)" in page                                      # 26 flour instead of 25


def test_switching_off_keeps_the_recipes_and_runs(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post(B + "/manufacture/make", data=make_data(USED))
    switch(client, on=False)
    assert client.post(B + "/manufacture/make", data=make_data(USED)).status_code == 404
    assert Recipe.query.count() == 1 and ProductionRun.query.count() == 1 and product("Bread").quantity == 192
    switch(client)
    assert b"MK-01" in client.get(B + "/manufacture/").data


def test_new_products_count_in_qop(client, make_user, sign_in):
    """QoP (quantity of preference) replaced "pcs": every product counts in QoP; the business knows what one is."""
    make_user()
    sign_in()
    client.post(BUY, data=purchase(name="Cement 50 kg", quantity="10", unit_cost="12000"))
    assert product("Cement 50 kg").unit == "QoP"
    assert "(QoP)" in client.get(B + "/stock/").data.decode()


def test_the_windows_app_makes_with_the_websites_forms(client, make_user):
    """The desktop app: its own Manufacture page (/api/v1/manufacture), and Make goes through the website's form
    (bridge)."""
    from tests.test_api import api_sign_in, get
    from tests.test_api_pages import post

    make_user()
    token = api_sign_in(client)
    assert get(client, "/manufacture", token).status_code == 404                  # off: no page
    assert not any(p["key"] == "manufacture" for p in get(client, "/me", token).get_json()["pages"])
    for name, qty, cost in (("Flour", 100, 800), ("Sugar", 10, 1500), ("Yeast", 5, 6000), ("Bread bags", 1000, 20)):
        post(client, "/stock/buy", token, {"mode": "new", "name": name, "quantity": qty, "unit_cost": cost,
                                           "date": date.today().isoformat(), "notes": "Cash"})
    assert post(client, "/web/settings/manufacturing", token, {"on": "1"}).get_json()["ok"]
    ids = {p.name: p.id for p in Product.query}
    res = post(client, "/web/manufacture/recipe", token, {"mode": "new", "name": "Bread", "makes": 200,
                                                     "input_product": [ids[n] for n, _ in BREAD], "input_qty": [q for _, q in BREAD]})
    assert res.get_json()["ok"], res.get_json()
    page = get(client, "/manufacture", token).get_json()
    assert page["recipes"][0]["name"] == "Bread" and page["recipes"][0]["item_cost"] == 165 and page["recipes"][0]["unit"] == "QoP"
    bad = post(client, "/web/manufacture/make", token, {"recipe": product("Bread").sku, "batches": 10, "made": 2000,
                                                   "input_product": [ids["Flour"]], "input_qty": [250]}).get_json()
    assert bad["ok"] is False and "Not enough in stock" in bad["errors"]["making_error"]
    good = post(client, "/web/manufacture/make", token, {"recipe": product("Bread").sku, "batches": 1, "made": 200, "spoiled": 8,
                                                    "other_cost": 2000, "other_note": "firewood",
                                                    "occurred_on": date.today().isoformat(),
                                                    "input_product": [ids[n] for n, _ in USED], "input_qty": [q for _, q in USED]})
    assert good.get_json()["ok"], good.get_json()
    report = get(client, "/manufacture", token).get_json()
    run = report["runs"][0]
    assert run["no"] == "MK-01" and run["unit_cost"] == 186 and run["good"] == 192
    assert report["totals"]["runs"] == 1 and report["products"][0]["unit_cost"] == 186
    bread = report["products"][0]["id"]                      # Inputs ↔ Outputs threads: what each product's runs used
    assert sorted(report["links"][str(bread)]) == sorted(str(ids[n]) for n, _ in USED)
    assert {i["id"] for i in report["inputs"]} == {ids[n] for n, _ in USED}
    me = get(client, "/me", token).get_json()
    assert me["business"]["manufacturing"] is True and any(p["key"] == "manufacture" for p in me["pages"])


def test_correcting_an_input_purchase_corrects_what_was_made(client, make_user, sign_in):
    """Flour bought at 800 was really 1,000: the run that used it, and the bread it made, cost what they really cost."""
    from tests.business.test_review import edit_purchase

    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post(B + "/manufacture/make", data=make_data(USED))
    flour_buy = StockMovement.query.filter_by(kind="purchase", product_id=product("Flour").id).one()
    res = client.post(f"{B}/stock/purchases/{flour_buy.id}/edit",
                      data=edit_purchase(quantity="100", unit_cost="1000", note="Paid cash"))
    assert res.status_code == 302
    run = ProductionRun.query.one()
    assert run.inputs_cost == 33_800 + 26 * 200 and run.total_cost == 41_000 and run.unit_cost == 214   # 41,000 ÷ 192
    assert product("Bread").stock_value == 41_000
    # everything bought (at its corrected price) = what is in stock, nothing lost on the way
    bought = sum(t.amount for t in Transaction.query.filter(Transaction.source.in_(("stock_movement", "production"))))
    assert bought == sum(p.stock_value for p in Product.query)


def test_a_cancelled_run_can_be_deleted_and_its_number_is_never_used_again(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    client.post(B + "/manufacture/make", data=make_data(USED))
    client.post(B + "/manufacture/delete", data={"run": "MK-01"})
    assert ProductionRun.query.count() == 1                                 # not cancelled: it can't be deleted
    client.post(B + "/manufacture/cancel", data={"run": "MK-01"})
    assert client.post(B + "/manufacture/delete", data={"run": "MK-01"}).status_code == 302
    assert ProductionRun.query.count() == 0 and product("Flour").quantity == 100
    client.post(B + "/manufacture/make", data=make_data(USED))
    assert ProductionRun.query.one().txn_no == "MK-02"
