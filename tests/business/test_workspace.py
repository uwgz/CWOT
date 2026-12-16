"""Signed-in business pages live under the business username: /kigaliretail/stock/ …"""
from app.models import Business, Notification, Role
from tests.business.test_sales import add_product, sale_data


def test_signing_in_lands_under_the_business_username(client, make_user, sign_in):
    make_user()
    res = sign_in(follow=False)
    assert res.status_code == 302
    assert client.get("/").headers["Location"].endswith("/kigaliretail/dashboard/")
    page = client.get("/kigaliretail/dashboard/").data
    assert b'href="/kigaliretail/stock/"' in page and b'href="/kigaliretail/sales/"' in page
    assert client.get("/kigaliretail/").headers["Location"].endswith("/")          # the business's own home


def test_signed_out_pages_go_to_their_businesss_sign_in(client, make_user):
    make_user()
    assert client.get("/firm/login").status_code == 200
    # not signed in: straight to this business's own sign-in page (no business username to type)
    assert client.get("/kigaliretail/stock/").headers["Location"] == "/kigaliretail/login/?next=/kigaliretail/stock/"


def test_another_business_address_leads_back_to_your_own(client, make_user, sign_in):
    make_user()
    other = make_user(business="Kigali Agro", username="eric.n", name="Eric N")
    seeds = add_product(other, name="Seeds", qty=5)
    sign_in()
    res = client.get("/kigaliagro/stock/?q=rice")
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/stock/?q=rice")
    assert b"Seeds" not in client.get("/kigaliagro/stock/", follow_redirects=True).data
    # a form sent to another business's address is refused, and nothing is recorded there
    assert client.post("/kigaliagro/sales/new", data=sale_data([(seeds.id, 1, 1000)])).status_code == 404


def test_firm_page_addresses_lead_to_your_business(client, make_user, sign_in):
    make_user()
    res = client.get("/firm/finance/?kind=expense")                                    # e.g. a link in an old email
    assert res.status_code == 302 and res.headers["Location"].startswith("/firm/login")
    sign_in()
    res = client.get("/firm/finance/?kind=expense")
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/finance/?kind=expense")
    assert client.post("/firm/notifications/read-all").status_code == 307             # a form keeps its data
    assert client.get("/firm/nowhere/").status_code == 404


def test_notification_links_open_the_business_page(client, make_user, sign_in):
    boss = make_user()
    add_product(boss, name="Sugar 1kg", qty=3, min_level=10)
    sign_in()
    client.get("/kigaliretail/notifications/")
    note = Notification.query.filter_by(user_id=boss.id).first()
    assert note.link.startswith("/firm/")                                              # stored without a business
    res = client.get(f"/kigaliretail/notifications/{note.id}")
    assert res.headers["Location"].endswith("/kigaliretail/stock/")


def test_business_usernames_cannot_be_site_addresses():
    for name in ("about", "signin", "static", "settings", "admin"):
        assert Business.username_problem(name), name
    assert Business.username_problem("kigaliretail") is None


def test_staff_also_work_under_the_username(client, make_user, sign_in):
    make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    sign_in(username="kevin.n")
    assert client.get("/").headers["Location"].endswith("/kigaliretail/sales/")
    assert client.get("/kigaliretail/sales/").status_code == 200


def test_a_business_address_skips_the_business_username_step(app, client, make_user):
    from urllib.parse import unquote

    from tests.conftest import PASSWORD, enter_code

    make_user()
    res = client.get("/kigaliretail/")                                             # a shared link, signed out
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/login/")
    page = client.get("/kigaliretail/login/").get_data(as_text=True)               # step 2, the business already chosen
    assert "Kigali Retail" in page

    res = client.get("/kigaliretail/stock/?q=rice")                                # a page: back there after signing in
    assert unquote(res.headers["Location"]).endswith("/kigaliretail/login/?next=/kigaliretail/stock/?q=rice")
    res = client.post(res.headers["Location"], data={"username": "jody.d", "password": PASSWORD})
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/login/code/")
    res = enter_code(client, "/firm")
    assert res.headers["Location"].endswith("/kigaliretail/stock/?q=rice")

    client.post("/firm/logout")
    assert client.get("/nosuchshop/").headers["Location"].endswith("/firm/login")     # unknown: the usual first step
    Business.query.filter_by(username="kigaliretail").first().is_active = False
    from app.extensions import db
    db.session.commit()
    assert client.get("/kigaliretail/").headers["Location"].endswith("/firm/login")   # switched off: step 1 explains why


def test_saved_links_get_their_part_prefix():
    from app.utils.security import current_link

    assert current_link("/stock/", "/firm") == "/firm/stock/"
    assert current_link("/firm/stock/", "/firm") == "/firm/stock/"
    assert current_link("//evil.example", "/firm") is None
