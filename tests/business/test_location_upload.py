"""Stock → Add location → Upload a list: a JSON file of names, ranges filled in, names already there skipped."""
import io
import json

import pytest

from app.models import Location, Role
from app.routes.business.stock import locations

UP = "/kigaliretail/stock/locations/upload"


def names(business_id):
    return sorted(n for (n,) in Location.query.filter_by(business_id=business_id).with_entities(Location.name))


def upload(client, data, raw=None):
    body = raw if raw is not None else json.dumps(data).encode()
    return client.post(UP, data={"file": (io.BytesIO(body), "locations.json")}, content_type="multipart/form-data",
                       follow_redirects=True)


def test_ranges_are_filled_in():
    got = locations.names_from_json(b'["SH:A-{01-05}-{01-05}"]')
    assert len(got) == 25 and got[0] == "SH:A-01-01" and got[-1] == "SH:A-05-05" and "SH:A-03-04" in got
    assert locations.names_from_json(b'{"locations": ["SH:{B-D}-1"]}') == ["SH:B-1", "SH:C-1", "SH:D-1"]
    assert locations.names_from_json(b'[{"name": "Fridge {8-10}"}]') == ["Fridge 8", "Fridge 9", "Fridge 10"]
    assert locations.names_from_json('\ufeff["Back store", "back  store", "Shelf A"]'.encode()) == ["Back store", "Shelf A"]


@pytest.mark.parametrize("raw, problem", [
    (b"", "Choose a JSON file"), (b"Shelf A, Shelf B", "isn't a JSON file"), (b'{"shelves": []}', "Put the names in a list"),
    (b"[1, 2]", "a name in quotes"), (b'["{1-5}-{A-b}"]', "capital and small"), (b'["{1-B}"]', "mixes a number"),
    (b'["X-{1-40}-{1-40}"]', "more than 1,000"), (json.dumps(["x" * 61]).encode(), "longer than 60"),
])
def test_files_that_cannot_be_read(raw, problem):
    with pytest.raises(locations.LocationError, match=problem):
        locations.names_from_json(raw)


def test_upload_adds_the_new_ones_only(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post("/kigaliretail/stock/locations", data={"loc-name": "SH:A-01-01"})
    page = upload(client, {"locations": ["SH:A-{01-02}-{01-02}", "Bulk H/W", "Back store"]}).get_data(as_text=True)
    assert "4 locations added. 2 were already there." in page
    assert names(user.business_id) == ["Back store", "Bulk H/W", "SH:A-01-01", "SH:A-01-02", "SH:A-02-01", "SH:A-02-02"]
    assert "Nothing to add" in upload(client, ["back store"]).get_data(as_text=True)
    page = upload(client, None, raw=b"not json").get_data(as_text=True)
    assert "a JSON file we can read" in page and len(names(user.business_id)) == 6


def test_the_windows_app_sends_the_text(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post(UP, data={"list": '["Shelf {A-C}"]'})
    assert {"Shelf A", "Shelf B", "Shelf C"} <= set(names(user.business_id))


def test_example_and_who_may(client, make_user, sign_in):
    make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    sign_in()
    res = client.get("/kigaliretail/stock/locations/example.json")
    assert res.status_code == 200 and locations.names_from_json(res.data)[:2] == ["Back store", "Fridge 2"]
    got = locations.names_from_json(res.data)
    assert "SH:B-01-01-04" in got and "SH:B-02-01-02" in got and len(got) == 66      # long items: wide places
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert "Download a sample" in page and "Ask CountWell One support" in page and "A range like" not in page
    client.post("/firm/logout")
    sign_in(username="kevin.n")
    assert client.post(UP, data={"list": '["Shelf Z"]'}).status_code in (302, 403)
    assert Location.query.filter_by(name="Shelf Z").count() == 0


def test_a_long_product_gets_one_wide_place(client, make_user, sign_in):
    """SH:A-02-01-03: shelf A, level 2, places 01 to 03 as one place, for a long product (pipes, iron sheets)."""
    user = make_user()
    sign_in()
    assert locations.shelf_place("SH:A-02-01-03") == ("A", 2, 1, 3)
    assert locations.shelf_place("SH:A-02-03") == ("A", 2, 3, 3) and locations.shelf_place("Back store") is None
    page = client.post("/kigaliretail/stock/locations", data={"loc-name": "SH:A-02-01-03"}, follow_redirects=True).get_data(as_text=True)
    assert "Wide places come from a file" in page and "SH:A-02-01-03" not in names(user.business_id)   # file only
    with pytest.raises(locations.LocationError, match="the last place comes after the first"):
        locations.read_upload(b'["SH:A-03-03-01"]')
    page = upload(client, {"locations": ["SH:B-01-{01-02}", "SH:B-01-01-02"]}).get_data(as_text=True)
    assert "SH:B-01-01-02 over SH:B-01-01, SH:B-01-02" in page


def test_the_file_can_set_level_heights(client, make_user, sign_in):
    """{"locations": […], "heights": {"B-01": "very_tall", "{C-D}-01": "tall"}}: the 3D view's level heights."""
    from app.models import ShelfLevel

    user = make_user()
    sign_in()
    names, heights, shelves = locations.read_upload(
        b'{"locations": ["SH:B-01-01-04"], "heights": {"B-01": "very tall", "{C-D}-01": "tall"}, "shelves": {"b": "Long Items"}}')
    assert names == ["SH:B-01-01-04"] and heights == {("B", 1): "very_tall", ("C", 1): "tall", ("D", 1): "tall"}
    assert shelves == {"B": "Long Items"}
    with pytest.raises(locations.LocationError):
        locations.read_upload(b'{"locations": ["Shelf A"], "heights": {"B-01": "huge"}}')
    with pytest.raises(locations.LocationError):
        locations.read_upload(b'{"locations": ["Shelf A"], "heights": {"Shelf B": "tall"}}')
    page = upload(client, {"locations": ["SH:B-01-01-04"], "heights": {"B-01": "very_tall", "B-02": "low"}}).get_data(as_text=True)
    assert "1 location added." in page and "2 level heights set" in page
    assert {(s.unit, s.level): s.size for s in ShelfLevel.query.filter_by(business_id=user.business_id)} == \
        {("B", 1): "very_tall", ("B", 2): "low"}
    page = upload(client, {"locations": ["SH:B-01-01-04"], "heights": {"B-02": "normal"}}).get_data(as_text=True)
    assert "No new locations" in page and ShelfLevel.query.count() == 1          # normal: back to the default
