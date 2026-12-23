"""Stock → ≡ → 3D view: every location with what it holds (website and app), and the ≡ menu on the Locations card."""
from tests.business.test_locations import place
from tests.business.test_sales import add_product
from tests.test_api import API, api_sign_in, auth


def _stocked(user):
    beans = place(add_product(user, "Amabati Ifarasi", qty=30, sku="AMAB3954"), **{"SH:A-02-01": 10, "SH:C-01-03": 15,
                                                                                   "Bulk H/W": 5})
    place(add_product(user, "Cement 50kg", qty=4, sku="CEME1004"), **{"SH:A-01-01": 4})
    return beans


def test_the_shelves_say_what_each_place_holds(client, make_user, sign_in):
    user = make_user()
    sign_in()
    _stocked(user)
    got = client.get("/kigaliretail/stock/shelves").get_json()
    where = {loc["name"]: loc["items"] for loc in got["locations"]}
    assert where["SH:A-02-01"] == [["AMAB3954", "Amabati Ifarasi", 10]]
    assert where["Bulk H/W"] == [["AMAB3954", "Amabati Ifarasi", 5]]
    assert where["SH:A-01-01"] == [["CEME1004", "Cement 50kg", 4]]
    assert ["AMAB3954", "Amabati Ifarasi"] in got["products"] and len(got["products"]) == 2


def test_the_app_gets_the_same(client, make_user):
    user = make_user()
    _stocked(user)
    token = api_sign_in(client)
    got = client.get(API + "/stock/shelves", headers=auth(token)).get_json()
    assert {loc["name"]: loc["items"] for loc in got["locations"]}["SH:C-01-03"] == [["AMAB3954", "Amabati Ifarasi", 15]]


def test_the_locations_card_has_one_more_menu(client, make_user, sign_in):
    user = make_user()
    add_product(user, "Amabati Ifarasi", qty=3, sku="AMAB3954")                         # (the card shows with stock)
    sign_in()
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    menu = page[page.index("data-more-menu"):page.index("</details>", page.index("data-more-menu"))]
    assert "Print labels" in menu and "Add location" in menu and "3D view" in menu
    assert 'data-open-modal="shelvesModal"' in menu and "max-lg:hidden" in menu   # large screens only
    assert 'id="shelvesModal"' in page and "js/shelves3d.js" in page


def test_the_app_and_the_website_draw_with_the_same_file():
    import os

    root = os.path.join(os.path.dirname(__file__), "..", "..")
    site = open(os.path.join(root, "public", "static", "js", "shelves3d.js"), encoding="utf-8").read()
    app = open(os.path.join(root, "desktop", "app", "public", "vendor", "shelves3d.js"), encoding="utf-8").read()
    assert site == app


def test_a_manager_sets_how_tall_a_level_is(client, make_user, sign_in):
    """Products are not all the same size: a level can be drawn Low, Normal, Tall or Very tall (managers)."""
    from app.models import ShelfLevel
    from tests.test_api_pages import post

    make_user()
    make_user(username="eric.n", role="staff", name="Eric N")
    sign_in(username="eric.n")
    assert client.get("/kigaliretail/stock/shelves").get_json()["can_size"] is False
    assert client.post("/kigaliretail/stock/shelves/height", data={"unit": "A", "level": "2", "size": "tall"}).status_code == 403
    client.post("/firm/logout")

    sign_in()
    fetch = {"X-Requested-With": "fetch"}
    res = client.post("/kigaliretail/stock/shelves/height", data={"unit": "a", "level": "2", "size": "tall"}, headers=fetch)
    assert res.get_json() == {"ok": True}
    got = client.get("/kigaliretail/stock/shelves").get_json()
    assert got["can_size"] is True and got["heights"] == {"A-2": "tall"}
    client.post("/kigaliretail/stock/shelves/height", data={"unit": "A", "level": "2", "size": "very_tall"}, headers=fetch)
    assert ShelfLevel.query.one().size == "very_tall"
    assert client.post("/kigaliretail/stock/shelves/height", data={"unit": "A", "level": "2", "size": "huge"},
                       headers=fetch).status_code == 422
    client.post("/kigaliretail/stock/shelves/height", data={"unit": "A", "level": "2", "size": "normal"}, headers=fetch)
    assert ShelfLevel.query.count() == 0                                                # normal: nothing kept

    token = api_sign_in(client)                                                         # the Windows app
    assert post(client, "/web/stock/shelves/height", token, {"unit": "B", "level": "1", "size": "low"}).get_json()["ok"]
    assert client.get(API + "/stock/shelves", headers=auth(token)).get_json()["heights"] == {"B-1": "low"}
