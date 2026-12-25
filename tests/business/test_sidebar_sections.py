"""The sidebar in sections, like YouTube's: Business, People and Files open and close; the choice is kept in a
cookie; a section with one page shows just that page; the section holding the open page is always open."""
from app.models import Role
from app.navigation import nav_blocks, visible_nav


def _shape(blocks):
    return [(b["section"], [p["key"] for p in b["pages"]]) if "pages" in b else b["key"] for b in blocks]


def test_sections_for_an_administrator_and_for_view_only(make_user):
    admin = make_user()
    shape = _shape(nav_blocks(visible_nav(admin)))
    assert shape[0] == "dashboard" and shape[-1] == "settings"
    assert ("business", ["sales", "partners", "stock", "finance", "reports"]) in shape
    assert ("people", ["todo", "employees", "org", "surveys"]) in shape
    assert ("files", ["documents", "notes"]) in shape
    viewer = make_user(username="vic.v", role=Role.VIEW_ONLY)
    assert _shape(nav_blocks(visible_nav(viewer)))[0] == "reports"      # Business has only Reports: just the page


def test_closed_sections_are_kept_and_the_open_page_opens_its_own(client, make_user, sign_in):
    admin = make_user()
    blocks = nav_blocks(visible_nav(admin), ["files"], {"sales": 2})
    files = next(b for b in blocks if b.get("section") == "files")
    business = next(b for b in blocks if b.get("section") == "business")
    assert files["closed"] and not business["closed"] and business["dot"]
    sign_in()
    client.set_cookie("cw-nav-closed", "people,files")
    page = client.get("/kigaliretail/todo/").get_data(as_text=True)
    assert 'data-nav-section="people">' in page                         # holds To do: open
    assert 'data-nav-section="files" data-closed>' in page
