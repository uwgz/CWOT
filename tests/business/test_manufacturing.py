"""Manufacturing (Settings → Manufacturing): recipes, Make (five locked steps), cancelling a run, the Production report.

The example all the way through: a bakery. Recipe: 1 batch makes 200 Bread — 25 Flour, 2 Sugar, 1 Yeast, 200 Bread bags.
One run, really used 26 Flour, 200 made, 8 spoiled, 2,000 of firewood:
inputs 20,800 + 3,000 + 6,000 + 4,000 = 33,800, + 2,000 = 35,800 for 192 good loaves → 186 a loaf.
"""
from tests.conftest import general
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
    """What a recipe makes is made here: a new product typed in (mode new), never a bought one."""
    data = MultiDict({"mode": "new", "product_type": general(), "name": "Bread", "makes": "200", "note": "Bake 35 minutes at 200°"})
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


ASKED = ("Labour", "Electricity", "Fuel", "Transport", "Packaging", "Tax")


def all_costs(**amounts):
    """Step 2's form: every kind of cost with an amount (0 if none), e.g. all_costs(Fuel="2000")."""
    form = MultiDict()
    for kind in ASKED:
        form.add("cost_kind", kind)
        form.add("cost_amount", amounts.get(kind, "0"))
    return form


def make(client, data, ref=None, path=B):
    """Make, step by step as the pop-ups send it: 1 materials, 2 extra costs (labour; other costs as Fuel: the
    firewood), 3 results, 4 selling price, 5 notes. The first step refused is returned, else the last."""
    ref = ref or data.get("recipe")
    url = f"{path}/manufacture/make/{ref}/"
    one = MultiDict({"batches": data.get("batches", "1")})
    for pid, qty in zip(data.getlist("input_product"), data.getlist("input_qty")):
        one.add("input_product", pid)
        one.add("input_qty", qty)
    costs = MultiDict()                       # every kind gets an amount, 0 if none (make_steps.ASKED_KINDS)
    for kind in ("Labour", "Electricity", "Fuel", "Transport", "Packaging", "Tax"):
        costs.add("cost_kind", kind)
        costs.add("cost_amount", data.get({"Labour": "labour_cost", "Fuel": "other_cost"}.get(kind, ""), "") or "0")
    p = Product.query.filter_by(sku=ref).first()
    steps = [one, costs, {"made": data.get("made", ""), "spoiled": data.get("spoiled", "0"), "occurred_on": data.get("occurred_on", "")},
             {"profit_pct": "10", "price": str((p.selling_price or 300) if p else 300)}, {"note": data.get("note", "")}]
    for n, form in enumerate(steps, 1):
        res = client.post(url + str(n), data=form)
        if res.status_code != 302 or n == 5:
            return res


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
    assert client.post(B + "/manufacture/make/BREA0001/1", data={}).status_code == 404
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


def test_a_recipe_makes_a_made_product_never_a_bought_one(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    recipe = write_recipe(client)                                                  # "Bread", typed: a new made product
    bread = product("Bread")
    assert recipe.product_id == bread.id and recipe.makes == 200 and bread.quantity == 0 and bread.made is True
    assert [(i.product.name, i.quantity) for i in recipe.inputs] == BREAD
    assert StockMovement.query.filter_by(product_id=bread.id).count() == 0          # nothing bought, nothing made yet
    page = client.get(B + "/manufacture/").data.decode()
    assert "Materials" in page and "200 QoP" in page and "33,000" in page          # 20,000 + 3,000 + 6,000 + 4,000
    assert "Remake a product" in page and f'<option value="{bread.id}">Bread · {bread.sku}</option>' in page
    assert f'<option value="{product("Flour").id}">' not in page.split('id="rcProduct"')[1].split("</select>")[0]
    # a bought product can't be claimed as made, even picked by its number
    res = client.post(B + "/manufacture/recipe", data=recipe_data([("Sugar", 1)], mode="remake", product_id=str(product("Flour").id)))
    assert res.status_code == 422 and Recipe.query.count() == 1
    # a made one may have a bought one's name: two products, the made one tagged
    res = client.post(B + "/manufacture/recipe", data=recipe_data([("Sugar", 1)], name="Flour"))
    assert res.status_code == 302
    assert {(p.name, p.made) for p in Product.query.filter_by(name="Flour")} == {("Flour", False), ("Flour", True)}
    stock = client.get(B + "/stock/").get_data(as_text=True)
    assert ">Made</span>" in stock
    # Stock → Buy never offers a made product
    made_flour = Product.query.filter_by(name="Flour", made=True).one()
    res = client.post(BUY, data=purchase(mode="refill", product_id=str(made_flour.id), name="", quantity="5", unit_cost="100"))
    assert res.status_code == 422 and made_flour.quantity == 0


def test_recipe_mistakes_are_explained(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    res = client.post(B + "/manufacture/recipe", data=recipe_data([]))
    assert res.status_code == 422 and b"Add at least one input" in res.data
    res = client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, makes="0"))
    assert res.status_code == 422 and b"How many does one batch make" in res.data
    res = client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, name=" "))           # nothing typed
    assert res.status_code == 422 and b"Remake a product" in res.data and Recipe.query.count() == 0
    res = client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, mode="remake", product_id=""))   # nothing picked
    assert res.status_code == 422 and Recipe.query.count() == 0
    res = client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, note=""))           # the website needs a note
    assert res.status_code == 422 and b"Write a note" in res.data and Recipe.query.count() == 0


def test_make_goes_step_by_step_each_locked_and_restart_starts_again(client, make_user, sign_in):
    from app.models import ProductionDraft

    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    ref = product("Bread").sku
    url = f"{B}/manufacture/make/{ref}/"
    page = client.get(B + "/manufacture/").get_data(as_text=True)
    assert 'data-submenu="Make"' in page and 'data-open-modal="makeModal"' not in page      # Make: in the ⋮ menu only
    assert b"Step 1 of 5" in client.get(f"{B}/manufacture/?make={ref}").data
    res = client.post(url + "5", data={"note": "x"})                                      # can't start with notes
    assert res.status_code == 422 and b"Finish step 1 first" in res.data
    steps = MultiDict({"batches": "1"})
    for name, qty in USED:
        steps.add("input_product", str(product(name).id))
        steps.add("input_qty", str(qty))
    assert client.post(url + "1", data=steps).status_code == 302
    res = client.post(url + "1", data=steps)                                              # done: locked
    assert res.status_code == 422 and b"locked" in res.data
    assert b"Step 2 of 5" in client.get(f"{B}/manufacture/?make={ref}").data
    page = client.get(B + "/manufacture/").get_data(as_text=True)
    assert "Making · step 2 of 5" in page and 'aria-current="true" data-menu-label="1. Materials"' in page
    assert client.post(url + "2", data=MultiDict([("cost_kind", "Labour"), ("cost_amount", "-1")])).status_code == 422
    # Restart: the steps done go, step 1 again; nothing had moved
    assert client.post(f"{B}/manufacture/make/{ref}/restart").status_code == 302
    assert ProductionDraft.query.count() == 0 and b"Step 1 of 5" in client.get(f"{B}/manufacture/?make={ref}").data
    assert product("Flour").quantity == 100 and ProductionRun.query.count() == 0
    # a run needs a note, at the end
    res = make(client, make_data(USED, note=""))
    assert res.status_code == 422 and b"Write a note about this run" in res.data and ProductionRun.query.count() == 0
    assert client.post(url + "5", data={"note": "Morning batch"}).status_code == 302 and ProductionRun.query.count() == 1


def test_make_moves_stock_and_costs_the_bread_at_what_it_really_took(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    assert make(client, make_data(USED)).status_code == 302
    run = ProductionRun.query.one()
    assert run.txn_no == "MK-01" and run.good == 192
    assert run.inputs_cost == 33_800 and run.other_cost == 2_000 and run.total_cost == 35_800 and run.unit_cost == 186
    assert product("Flour").quantity == 74 and product("Sugar").quantity == 8 and product("Bread bags").quantity == 800
    bread = product("Bread")
    assert bread.quantity == 192 and bread.stock_value == 35_800 and bread.unit_cost == 186
    kinds = {(m.product.name, m.kind, m.quantity, m.txn_no) for m in StockMovement.query.filter(StockMovement.production_id == run.id)}
    assert ("Flour", "used", -26, "MK-01") in kinds and ("Bread", "made", 192, "MK-01") in kinds
    # the recipe was a plan (25 flour): the first run's 26 becomes the recipe, which is then locked
    assert {i.product.name: i.quantity for i in Recipe.query.one().inputs}["Flour"] == 26
    assert {u.product.name: (u.planned, u.quantity) for u in run.used}["Flour"] == (26, 26)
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
    make(client, make_data(USED))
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
    res = make(client, make_data([("Flour", 250), ("Sugar", 2)], batches="10", made="2000"))
    assert res.status_code == 422 and b"Not enough in stock" in res.data and b"Flour: 100 in stock, 250 needed" in res.data
    assert ProductionRun.query.count() == 0 and product("Flour").quantity == 100 and product("Bread").quantity == 0


def test_spoiled_must_leave_some_good_ones(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    res = make(client, make_data(USED, spoiled="200"))
    assert res.status_code == 422 and ProductionRun.query.count() == 0


def test_each_run_has_its_own_number(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    make(client, make_data(USED))
    # the second time: the recipe as the first run settled it (26 flour), nothing spoiled, no firewood
    make(client, make_data(USED, spoiled="0", other_cost=""))
    runs = ProductionRun.query.order_by(ProductionRun.id).all()
    assert [r.txn_no for r in runs] == ["MK-01", "MK-02"]
    assert runs[1].total_cost == 33_800 and runs[1].unit_cost == 169
    assert product("Bread").quantity == 392 and Transaction.query.filter_by(source="production").count() == 1


def test_cancel_gives_everything_back_and_keeps_the_run(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    make(client, make_data(USED))
    assert client.post(B + "/manufacture/cancel", data={"run": "MK-01"}).status_code == 302
    run = ProductionRun.query.one()
    assert run.cancelled_at is not None
    assert product("Flour").quantity == 100 and product("Bread").quantity == 0 and product("Flour").stock_value == 80_000
    assert StockMovement.query.filter(StockMovement.production_id == run.id).count() == 0
    assert Transaction.query.filter_by(source="production").count() == 0
    res = client.post(B + "/manufacture/cancel", data={"run": "MK-01"}, follow_redirects=True)
    assert b"already cancelled" in res.data
    # the next run still gets a new number (numbers never come back)
    make(client, make_data(USED))
    assert ProductionRun.query.filter(ProductionRun.cancelled_at.is_(None)).one().txn_no == "MK-02"


def test_a_run_whose_bread_was_sold_cannot_be_cancelled(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    make(client, make_data(USED))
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
    assert make(client, make_data(USED)).status_code == 302
    assert client.post(B + "/manufacture/cancel", data={"run": "MK-01"}).status_code == 302
    assert client.post(B + "/manufacture/delete", data={"run": "MK-01"}).status_code == 403
    client.post("/firm/logout")
    sign_in(username="kevin.n")                      # staff see stock, nothing more
    assert make(client, make_data(USED)).status_code == 403
    assert client.get(B + "/manufacture/").status_code == 403                    # the page is for managers and up


def test_the_production_report(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    make(client, make_data(USED))
    page = client.get(B + "/manufacture/").data.decode()
    assert "MK-01" in page and "Bread" in page and "186" in page
    assert "Difference" not in page.split('data-threads="inputs"')[1].split("</section>")[0]   # no column: the recipe is what was used


def test_switching_off_keeps_the_recipes_and_runs(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    make(client, make_data(USED))
    switch(client, on=False)
    assert make(client, make_data(USED)).status_code == 404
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
        post(client, "/stock/buy", token, {"mode": "new", "product_type": general(), "name": name, "quantity": qty, "unit_cost": cost,
                                           "date": date.today().isoformat(), "notes": "Cash"})
    assert post(client, "/web/settings/manufacturing", token, {"on": "1"}).get_json()["ok"]
    ids = {p.name: p.id for p in Product.query}
    res = post(client, "/web/manufacture/recipe", token, {"mode": "new", "product_type": general(), "name": "Bread", "makes": 200,
                                                     "input_product": [ids[n] for n, _ in BREAD], "input_qty": [q for _, q in BREAD]})
    assert res.get_json()["ok"], res.get_json()
    page = get(client, "/manufacture", token).get_json()
    assert page["recipes"][0]["name"] == "Bread" and page["recipes"][0]["item_cost"] == 165 and page["recipes"][0]["unit"] == "QoP"
    ref = product("Bread").sku
    bad = post(client, f"/web/manufacture/make/{ref}/1", token, {"batches": 10, "input_product": [ids["Flour"]],
                                                              "input_qty": [250]}).get_json()
    assert bad["ok"] is False and "Not enough in stock" in bad["errors"]["making_error"]
    for n, form in enumerate(({"batches": 1, "input_product": [ids[n] for n, _ in USED], "input_qty": [q for _, q in USED]},
                              {"cost_kind": list(ASKED), "cost_amount": [2000 if k == "Fuel" else 0 for k in ASKED]},
                              {"made": 200, "spoiled": 8, "occurred_on": date.today().isoformat()},
                              {"profit_pct": 10, "price": 300}, {"note": "Morning batch"}), 1):
        good = post(client, f"/web/manufacture/make/{ref}/{n}", token, form)
        assert good.get_json()["ok"], (n, good.get_json())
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
    make(client, make_data(USED))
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
    make(client, make_data(USED))
    client.post(B + "/manufacture/delete", data={"run": "MK-01"})
    assert ProductionRun.query.count() == 1                                 # not cancelled: it can't be deleted
    client.post(B + "/manufacture/cancel", data={"run": "MK-01"})
    assert client.post(B + "/manufacture/delete", data={"run": "MK-01"}).status_code == 302
    assert ProductionRun.query.count() == 0 and product("Flour").quantity == 100
    make(client, make_data(USED))
    assert ProductionRun.query.one().txn_no == "MK-02"


def test_labour_is_part_of_what_each_one_costs_and_paid_out_in_finance(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    res = make(client, make_data(USED, labour_cost="-5"))
    assert res.status_code == 422 and b"Step 2 of 5" in res.data and ProductionRun.query.count() == 0
    assert '<input type="hidden" name="cost_kind" value="Labour">' in res.get_data(as_text=True)   # step 2: every cost asked
    client.post(f"{B}/manufacture/make/{product('Bread').sku}/restart")
    # 2 workers × 5,000 = 10,000: 33,800 inputs + 10,000 labour + 2,000 firewood = 45,800 for 192 good → 239 a loaf
    assert make(client, make_data(USED, labour_cost="10000")).status_code == 302
    run = ProductionRun.query.one()
    assert run.labour_cost == 10_000 and run.total_cost == 45_800 and run.unit_cost == 239
    assert product("Bread").stock_value == 45_800
    paid = {t.category: t.amount for t in Transaction.query.filter_by(source="production")}
    assert paid == {"Production labour": 10_000, "Production costs": 2_000}
    assert all(t.kind == "stock" for t in Transaction.query.filter_by(source="production"))   # a cost of stock, not an expense
    assert client.post(B + "/manufacture/cancel", data={"run": run.txn_no}).status_code == 302    # cancelled: both go
    assert Transaction.query.filter_by(source="production").count() == 0


def test_inputs_and_outputs_show_a_run_only_once_all_its_steps_are_done(client, make_user, sign_in):
    """A run in progress (steps 1 to 4 done) is not in Inputs, Outputs or the runs: only Finish puts it there."""
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    ref = product("Bread").sku
    url = f"{B}/manufacture/make/{ref}/"
    one = MultiDict({"batches": "1"})
    for name, qty in USED:
        one.add("input_product", str(product(name).id))
        one.add("input_qty", str(qty))
    for n, form in enumerate((one, all_costs(Fuel="2000"),
                              {"made": "200", "spoiled": "8", "occurred_on": date.today().isoformat()},
                              {"profit_pct": "10", "price": "300"}), 1):
        assert client.post(url + str(n), data=form).status_code == 302
    page = client.get(B + "/manufacture/").get_data(as_text=True)
    assert "Nothing used in this period." in page and "Nothing made in this period." in page and "MK-01" not in page
    assert client.post(url + "5", data={"note": "Morning batch"}).status_code == 302          # all five done
    page = client.get(B + "/manufacture/").get_data(as_text=True)
    assert "Nothing used in this period." not in page and "Nothing made in this period." not in page and "MK-01" in page


def test_every_cost_is_asked_and_an_added_line_needs_its_type(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    ref = product("Bread").sku
    steps = MultiDict({"batches": "1"})
    for name, qty in USED:
        steps.add("input_product", str(product(name).id))
        steps.add("input_qty", str(qty))
    client.post(f"{B}/manufacture/make/{ref}/1", data=steps)
    page = client.get(f"{B}/manufacture/?make={ref}").get_data(as_text=True)
    assert all(f'name="cost_kind" value="{k}"' in page for k in ASKED) and "Select cost type…" in page
    res = client.post(f"{B}/manufacture/make/{ref}/2", data=MultiDict([("cost_kind", "Labour"), ("cost_amount", "5000")]))
    assert res.status_code == 422 and b"Enter an amount for every cost, 0 if none: Electricity" in res.data
    form = all_costs(Labour="5000")
    form.add("cost_kind", "")                                        # an added line with no type
    form.add("cost_amount", "300")
    assert b"Select the cost type" in client.post(f"{B}/manufacture/make/{ref}/2", data=form).data
    assert client.post(f"{B}/manufacture/make/{ref}/2", data=all_costs(Labour="5000")).status_code == 302


def test_a_used_recipe_is_locked_and_another_price_makes_a_twin(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    recipe = write_recipe(client)
    bread = product("Bread")
    make(client, make_data(USED))                                       # the first run sets Bread's price: 300
    assert bread.selling_price == 300 and bread.quantity == 192
    # locked: the recipe can't change, and Make takes its materials as they are
    res = client.post(B + "/manufacture/recipe", data=recipe_data(BREAD, recipe=bread.sku, makes="150"))
    assert res.status_code == 422 and b"locked" in res.data and recipe.makes == 200
    page = client.get(B + "/manufacture/").get_data(as_text=True)
    assert "locked: it was used" in page
    ref = bread.sku
    assert b"Locked: this recipe was used" in client.get(f"{B}/manufacture/?make={ref}").data
    more = MultiDict({"batches": "1"})
    more.add("input_product", str(product("Flour").id))
    more.add("input_qty", "50")                                         # tries to change the materials
    assert client.post(f"{B}/manufacture/make/{ref}/1", data=more).status_code == 302
    from app.models import ProductionDraft
    assert sorted(ProductionDraft.query.one().lines) == sorted([[product(n).id, q] for n, q in USED])   # the recipe (settled by run 1)
    client.post(f"{B}/manufacture/make/{ref}/2", data=all_costs())
    client.post(f"{B}/manufacture/make/{ref}/3", data={"made": "200", "spoiled": "0", "occurred_on": date.today().isoformat()})
    page = client.get(f"{B}/manufacture/?make={ref}").get_data(as_text=True)
    assert 'id="msTwin"' in page and "Bread [D]" in page
    # another price (350): a twin, "Bread [D]", with its own SKU; Bread keeps its price and stock
    client.post(f"{B}/manufacture/make/{ref}/4", data={"profit_pct": "10", "price": "350"})
    client.post(f"{B}/manufacture/make/{ref}/5", data={"note": "Evening"})
    twin = Product.query.filter_by(name="Bread [D]").one()
    assert twin.made and twin.copy_of_id == bread.id and twin.sku != bread.sku and twin.selling_price == 350
    assert twin.quantity == 200 and bread.quantity == 192 and bread.selling_price == 300
    assert ProductionRun.query.order_by(ProductionRun.id.desc()).first().product_id == twin.id
    # the same price as before (300): the same product, the same SKU
    for n, form in enumerate((MultiDict({"batches": "1"}), all_costs(),
                              {"made": "100", "spoiled": "0", "occurred_on": date.today().isoformat()},
                              {"profit_pct": "10", "price": "300"}, {"note": "Third"}), 1):
        assert client.post(f"{B}/manufacture/make/{ref}/{n}", data=form).status_code == 302, n
    assert bread.quantity == 292 and Product.query.filter(Product.name.like("Bread [D%")).count() == 1
    # a made product's price is fixed in Make: Stock can't change it
    res = client.post(f"{B}/stock/{bread.sku}/price", data={"selling_price": "999"}, follow_redirects=True)
    assert b"its price is set when it is made" in res.data and bread.selling_price == 300
    stock = client.get(B + "/stock/").get_data(as_text=True)
    assert "set in Make" in stock


def test_the_runs_table_keeps_batches_labour_and_other_costs_for_copy_only(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    write_recipe(client)
    make(client, make_data(USED, labour_cost="10000"))
    page = client.get(B + "/manufacture/").get_data(as_text=True)
    runs = page.split('id="runs"', 1)[1]
    assert '<th class="hidden">Batches</th>' in runs and '<th class="hidden">Labour</th>' in runs
    assert '<th class="hidden">Other costs</th>' in runs and "10,000" in runs


def test_the_first_run_settles_the_recipe_and_only_what_was_used_leaves_stock(client, make_user, sign_in):
    make_user()
    sign_in()
    bakery(client)
    recipe = write_recipe(client)                                     # the plan: 25 flour, 2 sugar, 1 yeast, 200 bags
    less = [("Flour", 20), ("Sugar", 2), ("Yeast", 1), ("Bread bags", 200)]
    make(client, make_data(less))                                     # really used: 20 flour
    assert product("Flour").quantity == 80                            # only what was used left stock
    assert {i.product.name: i.quantity for i in recipe.inputs}["Flour"] == 20
    # more than in stock: refused at step 1, nothing moves
    client.post(f"{B}/manufacture/make/{product('Bread').sku}/restart")
    res = client.post(f"{B}/manufacture/make/{product('Bread').sku}/1", data=MultiDict({"batches": "5"}))
    assert res.status_code == 422 and b"Not enough in stock" in res.data and product("Flour").quantity == 80
