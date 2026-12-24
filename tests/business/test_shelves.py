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


def test_heights_come_only_from_the_uploaded_list(client, make_user, sign_in):
    import io
    import json

    make_user()
    sign_in()
    assert client.post("/kigaliretail/stock/shelves/height", data={"unit": "A", "level": "2", "size": "tall"}).status_code in (404, 405)
    body = json.dumps({"locations": ["SH:A-02-01"], "heights": {"A-02": "tall"}}).encode()
    client.post("/kigaliretail/stock/locations/upload", data={"file": (io.BytesIO(body), "l.json")}, content_type="multipart/form-data")
    got = client.get("/kigaliretail/stock/shelves").get_json()
    assert got["heights"] == {"A-2": "tall"} and "can_size" not in got


def test_a_shelf_is_named_only_by_the_uploaded_list(client, make_user, sign_in):
    """"shelves": {"A": "Entrance Hall Shelf"} in the uploaded list names shelf A; otherwise it is "Shelf A"."""
    import io
    import json

    make_user()
    sign_in()
    assert client.get("/kigaliretail/stock/shelves").get_json()["names"] == {}
    assert client.post("/kigaliretail/stock/shelves/name", data={"unit": "A", "name": "Front"}).status_code in (404, 405)
    body = json.dumps({"locations": ["SH:A-01-01"], "shelves": {"A": " Entrance  Hall Shelf "}}).encode()
    page = client.post("/kigaliretail/stock/locations/upload", data={"file": (io.BytesIO(body), "l.json")},
                       content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True)
    assert "1 shelf name set." in page
    assert client.get("/kigaliretail/stock/shelves").get_json()["names"] == {"A": "Entrance Hall Shelf"}
    token = api_sign_in(client)                                                                 # the Windows app
    assert client.get(API + "/stock/shelves", headers=auth(token)).get_json()["names"] == {"A": "Entrance Hall Shelf"}
