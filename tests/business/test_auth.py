from app.extensions import db
from app.models import Role, User
from app.utils.security import generate_temp_password, password_problems, safe_next_url
from tests.conftest import PASSWORD, enter_code, take_code


def test_home_shows_the_landing_page_to_visitors(client):
    res = client.get("/")
    assert res.status_code == 200 and b"Your business accountant" in res.data and b'href="/signin"' in res.data   # Sign in: business or personal


def test_two_step_sign_in_lands_on_dashboard(client, make_user):
    make_user()
    res = client.post("/firm/login", data={"business": "  KigaliRetail "})  # one word; case and outer spaces don't matter
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/login/")   # step 2 at the business's address
    res = client.post("/kigaliretail/login/", data={"username": "Jody.D", "password": PASSWORD})
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/login/code/")   # the password is not enough
    assert client.get("/kigaliretail/notes/").status_code == 302                                   # not signed in yet
    res = enter_code(client)
    assert res.status_code == 302 and res.headers["Location"].endswith("/")
    assert client.get("/").headers["Location"].endswith("/kigaliretail/dashboard/")      # admins and managers start on the Dashboard
    page = client.get("/kigaliretail/dashboard/")
    assert page.status_code == 200 and b"Kigali Retail" in page.data


def test_staff_start_on_sales_and_view_only_on_org_chart(client, make_user, sign_in):
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    make_user(username="vera.v", role=Role.VIEW_ONLY, name="Vera V")
    sign_in(username="kevin.n")
    assert client.get("/").headers["Location"].endswith("/kigaliretail/sales/")
    client.post("/firm/logout")
    sign_in(username="vera.v")
    assert client.get("/").headers["Location"].endswith("/kigaliretail/org-chart/")


def test_unknown_business_shows_error(client):
    res = client.post("/firm/login", data={"business": "nobodyltd"})
    assert res.status_code == 200 and b"couldn&#39;t find a business" in res.data


def test_business_username_is_one_word(client, make_user):
    make_user()
    res = client.post("/firm/login", data={"business": "Kigali Retail"})
    assert res.status_code == 200 and b"one word" in res.data
    res = client.post("/firm/login", data={"business": "kigali-retail"})
    assert res.status_code == 200 and b"letters or numbers only" in res.data


def test_business_username_rules(app):
    from app.models import Business

    assert Business.create("Kigali Retail").username == "kigaliretail"
    assert Business.create("Kigali Shop", username="KgShop1").username == "kgshop1"
    for bad in ("kigali shop", "k", "kigali.shop"):
        try:
            Business.create("Another", username=bad)
            raise AssertionError(bad)
        except ValueError:
            pass


def test_credentials_step_needs_business_first(client):
    assert client.get("/firm/login/credentials").status_code == 404                     # the old address is gone
    res = client.get("/nosuchshop/login/")                                             # an unknown business: step 1
    assert res.status_code == 302 and res.headers["Location"].endswith("/firm/login")


def test_wrong_password_and_lockout(app, client, make_user):
    make_user()
    client.post("/firm/login", data={"business": "kigaliretail"})
    for _ in range(app.config["MAX_FAILED_LOGINS"]):
        res = client.post("/kigaliretail/login/", data={"username": "jody.d", "password": "nope"})
        assert b"Incorrect username or password" in res.data
    # Now locked, even with the right password
    res = client.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD})
    assert b"Too many wrong attempts" in res.data


def test_businesses_are_separate(client, make_user):
    make_user(business="Kigali Retail", username="jody.d", password="RetailPass1")
    make_user(business="Kigali Agro", username="jody.d", password="AgroPass1")
    client.post("/firm/login", data={"business": "kigaliagro"})
    res = client.post("/kigaliagro/login/", data={"username": "jody.d", "password": "RetailPass1"})
    assert b"Incorrect username or password" in res.data  # Retail's password doesn't open Agro
    client.post("/kigaliagro/login/", data={"username": "jody.d", "password": "AgroPass1"})
    res = enter_code(client, follow=True)
    assert b"Kigali Agro" in res.data and b"Kigali Retail" not in res.data


def test_temporary_password_forces_change(client, make_user, sign_in):
    make_user(must_change=True)
    res = sign_in(follow=False)
    assert res.headers["Location"].endswith("/firm/account/password")
    assert client.get("/kigaliretail/notes/").headers["Location"].endswith("/firm/account/password")  # blocked elsewhere
    res = client.post("/firm/account/password", data={"current_password": PASSWORD, "new_password": "BrandNew99", "confirm_password": "BrandNew99"})
    assert res.status_code == 302
    assert client.get("/kigaliretail/notes/").status_code == 200
    assert User.query.filter_by(username="jody.d").one().must_change_password is False


def test_weak_new_password_rejected(client, make_user, sign_in):
    make_user(must_change=True)
    sign_in()
    res = client.post("/firm/account/password", data={"current_password": PASSWORD, "new_password": "short", "confirm_password": "short"})
    assert b"at least 8 characters" in res.data


def test_sign_out_needs_post_and_returns_to_username_step(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.get("/firm/logout").status_code == 405
    res = client.post("/firm/logout")
    assert res.headers["Location"].endswith("/kigaliretail/login/")
    assert client.get("/kigaliretail/notes/").status_code == 302


def test_no_keep_me_signed_in(client, make_user, sign_in):
    """Money app: no long-lived "remember me" cookie; every sign-in needs the password and the emailed code."""
    make_user()
    sign_in()
    assert client.get_cookie("remember_token") is None
    client.post("/firm/logout")
    assert client.get("/kigaliretail/notes/").status_code == 302


def test_sign_in_code_is_emailed_and_checked(app, client, make_user):
    make_user()
    client.post("/firm/login", data={"business": "kigaliretail"})
    client.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD})
    mail = app.extensions["mail_outbox"][-1]
    assert mail["to"] == "jody.d@example.com" and mail["subject"].startswith("Your Kigali Retail sign-in code: ")
    code = mail["subject"][-6:]
    assert code.isdigit() and code in mail["text"]
    wrong = "000000" if code != "000000" else "111111"
    res = client.post("/kigaliretail/login/code/", data={"code": wrong})
    assert b"That code isn&#39;t right" in res.data and client.get("/kigaliretail/notes/").status_code == 302
    res = client.post("/kigaliretail/login/code/", data={"code": code})
    assert res.status_code == 302 and client.get("/kigaliretail/notes/").status_code == 200


def test_too_many_wrong_codes_means_starting_again(app, client, make_user):
    make_user()
    client.post("/firm/login", data={"business": "kigaliretail"})
    client.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD})
    code = take_code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(app.config["LOGIN_CODE_TRIES"] - 1):
        client.post("/kigaliretail/login/code/", data={"code": wrong})
    res = client.post("/kigaliretail/login/code/", data={"code": wrong})
    assert res.status_code == 302                                           # back to the password
    assert client.post("/kigaliretail/login/code/", data={"code": code}).status_code == 302
    assert client.get("/kigaliretail/notes/").status_code == 302                       # the right code no longer works


def test_an_old_code_stops_working(app, client, make_user):
    from datetime import timedelta
    from app.models import LoginCode
    from app.models.mixins import utcnow

    make_user()
    client.post("/firm/login", data={"business": "kigaliretail"})
    client.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD})
    code = take_code()
    row = LoginCode.query.one()
    row.expires_at = utcnow() - timedelta(seconds=1)
    db.session.commit()
    client.post("/kigaliretail/login/code/", data={"code": code})
    assert client.get("/kigaliretail/notes/").status_code == 302


def test_no_email_no_sign_in(client, make_user):
    make_user(email=None)
    client.post("/firm/login", data={"business": "kigaliretail"})
    res = client.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD})
    assert res.status_code == 200 and b"no email address" in res.data
    assert client.get("/kigaliretail/notes/").status_code == 302


def test_signed_out_after_ten_minutes_and_back_where_you_were(app, client, make_user, sign_in):
    import time
    from config import IDLE_TIMEOUT

    make_user()
    sign_in()
    assert client.get("/kigaliretail/finance/").status_code == 200
    with client.session_transaction() as s:
        s["last"] = time.time() - IDLE_TIMEOUT - 60
    res = client.get("/kigaliretail/finance/?kind=expense")
    assert res.status_code == 302
    loc = res.headers["Location"]
    assert loc.startswith("/kigaliretail/login/?") and "timeout=1" in loc and "next=" in loc and "finance" in loc
    assert client.get("/kigaliretail/notes/").status_code == 302                       # really signed out
    page = client.get(res.headers["Location"])
    assert b"without activity" in page.data
    nxt = loc.split("next=", 1)[1].split("&", 1)[0]
    client.post(f"/kigaliretail/login/?next={nxt}", data={"username": "jody.d", "password": PASSWORD})
    res = enter_code(client)
    assert res.headers["Location"].endswith("/kigaliretail/finance/?kind=expense")      # back where you were


def test_signed_in_pages_are_not_cached(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.get("/kigaliretail/notes/").headers.get("Cache-Control") == "no-store"


def test_roles_control_pages_and_sidebar(client, make_user, sign_in):
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    sign_in(username="kevin.n")
    assert client.get("/kigaliretail/finance/").status_code == 403
    assert client.get("/kigaliretail/sales/").status_code == 200
    page = client.get("/kigaliretail/sales/").data
    assert b'href="/kigaliretail/sales/"' in page and b'href="/kigaliretail/finance/"' not in page


def test_admin_sees_every_module(client, make_user, sign_in):
    make_user()
    sign_in()
    for url in ["/kigaliretail/dashboard/", "/kigaliretail/sales/", "/kigaliretail/finance/", "/kigaliretail/stock/", "/kigaliretail/employees/", "/kigaliretail/org-chart/", "/kigaliretail/notes/", "/kigaliretail/notifications/"]:
        assert client.get(url).status_code == 200, url
    for gone in ["/firm/chat/", "/firm/files/", "/firm/calendar/", "/firm/todo/"]:                 # removed: kept small on purpose
        assert client.get(gone).status_code == 404, gone


def test_open_redirect_blocked():
    assert safe_next_url("/kigaliretail/sales/") == "/kigaliretail/sales/"
    assert safe_next_url("//evil.com") is None
    assert safe_next_url("https://evil.com/x") is None


def test_password_helpers():
    pw = generate_temp_password()
    assert len(pw) == 12 and not password_problems(pw)
    assert password_problems("abc") == ["at least 8 characters", "a number"]


def test_closing_the_tab_does_not_sign_you_out(client, make_user, sign_in):
    """The sign-in cookie has an expiry date, so the browser keeps it when the tab or the browser closes."""
    make_user()
    sign_in()
    res = client.get("/kigaliretail/notes/")
    cookie = next((h for h in res.headers.getlist("Set-Cookie") if h.startswith("session=")), "")
    assert res.status_code == 200 and "Expires=" in cookie


def test_one_keepalive_for_business_too(client, make_user, sign_in):
    make_user()
    assert client.post("/keepalive").status_code == 401                  # not signed in
    sign_in()
    assert client.post("/keepalive").status_code == 204


def test_only_the_first_step_is_at_b_or_p(app, client, make_user):
    make_user()
    client.post("/firm/login", data={"business": "kigaliretail"})
    res = client.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD})
    assert res.headers["Location"].endswith("/kigaliretail/login/code/")
    assert client.get("/kigaliretail/login/code/").status_code == 200
    assert client.get("/kigaliretail/login/forgot/").status_code == 200
    for gone in ("/firm/login/code", "/firm/login/forgot", "/private/login/code"):
        assert client.get(gone).status_code == 404


def test_profile_and_password_pop_ups_answer_json(client, make_user, sign_in):
    """The account menu opens Profile and Change password as pop-ups that save with fetch (no page change)."""
    from app.models import User

    make_user()
    sign_in()
    popup = {"X-Requested-With": "fetch"}
    page = client.get("/kigaliretail/dashboard/").get_data(as_text=True)
    assert 'data-open-modal="profileModal"' in page and 'id="passwordModal"' in page

    zones = client.get("/firm/account/photo", headers=popup).get_json()
    assert ["Africa/Kigali", zones["zones"][0][1]] == zones["zones"][0] and zones["own"] == ""
    res = client.post("/firm/account/timezone", data={"timezone": "Mars/Base"}, headers=popup)
    assert res.status_code == 422 and res.get_json()["error"]
    res = client.post("/firm/account/timezone", data={"timezone": "Africa/Nairobi"}, headers=popup)
    assert res.get_json()["ok"] and User.query.one().timezone == "Africa/Nairobi"
    res = client.post("/firm/account/photo", data={}, headers=popup)
    assert res.status_code == 422 and res.get_json()["error"]

    res = client.post("/firm/account/password", headers=popup,
                      data={"current_password": "wrong", "new_password": "BrandNew99", "confirm_password": "BrandNew99"})
    assert res.status_code == 422 and "current_password" in res.get_json()["errors"]
    res = client.post("/firm/account/password", headers=popup,
                      data={"current_password": PASSWORD, "new_password": "BrandNew99", "confirm_password": "Other99x"})
    assert res.status_code == 422 and "confirm_password" in res.get_json()["errors"]
    res = client.post("/firm/account/password", headers=popup,
                      data={"current_password": PASSWORD, "new_password": "BrandNew99", "confirm_password": "BrandNew99"})
    assert res.get_json()["ok"] and User.query.one().check_password("BrandNew99")


def test_a_late_answer_never_signs_you_in_again_after_inactivity(app, client, make_user, sign_in):
    """Signed out after 60 minutes, a request still on its way (another tab, a background check) used to bring the
    old session back: the person looked signed in again and the sign-in form failed with "This page expired".
    Now that copy of the session is refused, and an expired sign-in form simply comes back fresh."""
    import time

    from config import IDLE_TIMEOUT

    make_user()
    sign_in()
    with client.session_transaction() as s:
        s["last"] = time.time() - IDLE_TIMEOUT - 5
        old = dict(s)                                    # the cookie a slow request still carries
    assert client.get("/kigaliretail/login/?timeout=1&next=/kigaliretail/notes/").status_code == 200   # signed out
    with client.session_transaction() as s:              # … and that slow request's answer puts it back
        s.clear()
        s.update(old)
    assert client.get("/kigaliretail/notes/").status_code == 302                        # refused: still signed out
    # a sign-in form whose session is gone comes back fresh instead of an error page
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        res = client.post("/kigaliretail/login/?timeout=1", data={"username": "jody.d", "password": PASSWORD,
                                                                   "csrf_token": "old"})
        assert res.status_code == 303 and "/kigaliretail/login/" in res.headers["Location"]
    finally:
        app.config["WTF_CSRF_ENABLED"] = False
