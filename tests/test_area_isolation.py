"""One sign-in at a time: business, Personal and platform never show each other's pages or names."""
from flask import g

from app.extensions import db
from app.models import PersonalUser
from tests.conftest import enter_code
from tests.personal.test_pages import EMAIL as P_EMAIL, PASSWORD as P_PW, person  # noqa: F401
from tests.test_platform import platform_sign_in


def get(client, path):
    g.pop("_login_user", None)          # (tests share one app context: no cached user between requests)
    return client.get(path)


def test_a_business_sign_in_opens_nothing_of_the_platform_or_personal(client, make_user, sign_in, person):  # noqa: F811
    make_user()
    sign_in()
    me = db.session.get(PersonalUser, person.id).username
    assert get(client, "/altar/").headers["Location"].startswith("/altar/login")
    assert get(client, "/private/").headers["Location"].startswith("/private/login")
    assert get(client, f"/{me}/").status_code == 404
    for path in ("/altar/login", "/altar/nothing-here", f"/{me}/", "/private/login"):
        assert "Jody D" not in get(client, path).get_data(as_text=True), path       # not even the top bar
    assert "Jody D" in get(client, "/kigaliretail/nothing-here/").get_data(as_text=True)  # (own address: own layout)


def test_the_platform_sign_in_replaces_a_business_one(client, make_user, sign_in):
    make_user()
    sign_in()
    g.pop("_login_user", None)
    platform_sign_in(client)
    assert get(client, "/kigaliretail/").headers["Location"].endswith("/kigaliretail/login/")
    assert "Jody D" not in get(client, "/kigaliretail/login/").get_data(as_text=True)
    assert get(client, "/altar/").status_code == 200


def test_a_personal_sign_in_opens_nothing_of_a_business_or_the_platform(client, make_user, person):  # noqa: F811
    make_user()
    g.pop("_login_user", None)
    client.post("/private/login", data={"email": P_EMAIL, "password": P_PW})
    enter_code(client, "/private")
    assert get(client, "/kigaliretail/finance/").headers["Location"].startswith("/kigaliretail/login/")
    assert get(client, "/altar/").headers["Location"].startswith("/altar/login")
    for path in ("/altar/login", "/altar/nothing-here"):
        assert "Amina K" not in get(client, path).get_data(as_text=True), path


def test_one_business_at_a_time_in_one_browser(client, make_user, sign_in):
    make_user()
    make_user(business="Other Co", username="eric.m", name="Eric M")
    sign_in()
    g.pop("_login_user", None)
    sign_in(business="Other Co", username="eric.m")          # a second business in the same browser: refused
    assert get(client, "/otherco/").headers["Location"] == "/kigaliretail/"
    assert get(client, "/otherco/login/").status_code == 302
    page = get(client, "/kigaliretail/dashboard/").get_data(as_text=True)
    assert "Jody D" in page and "Eric M" not in page


def test_order_return_and_stock_pop_ups_close_only_with_their_x(client, make_user, sign_in):
    import re
    make_user()
    sign_in()
    for path, ids in (("/kigaliretail/sales/", ("saleModal", "returnModal", "payModal")),
                      ("/kigaliretail/stock/", ("buyModal", "moveModal", "minModal"))):
        page = get(client, path).get_data(as_text=True)
        for i in ids:
            tag = re.search(rf'<div class="modal-bg" id="{i}"[^>]*>', page)
            assert tag and "data-stay" in tag.group(0), (path, i)
