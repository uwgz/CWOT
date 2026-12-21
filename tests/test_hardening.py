"""Security hardening: per-visitor limits, security headers, signing other devices out after a password change."""
import time

from flask import g

from app.extensions import db
from app.models import RateHit, User
from app.utils import ratelimit
from tests.conftest import PASSWORD, enter_code
from tests.personal.test_pages import EMAIL as P_EMAIL, PASSWORD as P_PASSWORD, person  # noqa: F401 (fixture)


def test_one_computer_cannot_try_sign_ins_without_end(app, client, make_user):
    make_user()
    app.config["RATE_LIMITS"] = True
    limit = ratelimit.LIMITS["signin"][0]
    for _ in range(limit):
        assert client.post("/firm/login", data={"business": "nosuchbusiness"}).status_code == 200
    res = client.post("/firm/login", data={"business": "kigaliretail"})
    assert res.status_code == 429 and b"Too many tries" in res.data
    # the same count covers the username + password step of every business
    assert client.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD}).status_code == 429
    assert client.get("/firm/login").status_code == 200                  # opening the page is never counted
    # another computer is not affected
    other = app.test_client()
    other_ip = {"REMOTE_ADDR": "10.0.0.9"}
    assert other.post("/firm/login", data={"business": "kigaliretail"}, environ_base=other_ip).status_code == 302
    # the next period starts again
    later = time.time() + ratelimit.LIMITS["signin"][1]
    with app.test_request_context(environ_base={"REMOTE_ADDR": "127.0.0.1"}):
        assert ratelimit.hit("signin", now=later) == 1


def test_password_reset_emails_are_limited(app, client, make_user):
    make_user()
    app.config["RATE_LIMITS"] = True
    for _ in range(ratelimit.LIMITS["reset"][0]):
        client.post("/kigaliretail/login/forgot/", data={"who": "jody.d"})
    assert client.post("/kigaliretail/login/forgot/", data={"who": "jody.d"}).status_code == 429


def test_limits_are_off_in_tests_unless_asked_and_never_stored_as_addresses(app, client, make_user):
    make_user()
    for _ in range(40):
        client.post("/firm/login", data={"business": "nosuchbusiness"})
    assert RateHit.query.count() == 0                                    # RATE_LIMITS is off in TestingConfig
    app.config["RATE_LIMITS"] = True
    client.post("/firm/login", data={"business": "nosuchbusiness"})
    key = RateHit.query.one().key
    assert key.startswith("signin:") and "127.0.0.1" not in key            # hashed


def test_old_counts_are_tidied(app):
    with app.test_request_context():
        long_ago = time.time() - 3 * 86400
        ratelimit.hit("signin", now=long_ago)
        ratelimit.hit("signin")
    assert RateHit.query.count() == 2
    ratelimit.forget_old()
    db.session.commit()
    assert RateHit.query.count() == 1


def test_security_headers_on_pages(client):
    res = client.get("/")
    csp = res.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp and "form-action 'self'" in csp
    watched = res.headers["Content-Security-Policy-Report-Only"]
    assert "default-src 'self'" in watched and "report-uri /csp-report" in watched
    assert res.headers["X-Frame-Options"] == "DENY" and res.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" not in client.get("/media/manifest/personal.webmanifest").headers           # only on pages


def test_csp_reports_are_accepted_without_a_form_token(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    body = '{"csp-report": {"blocked-uri": "https://evil.example/x.js", "violated-directive": "script-src"}}'
    assert client.post("/csp-report", data=body, content_type="application/csp-report").status_code == 204
    assert client.post("/csp-report", data="not json", content_type="application/csp-report").status_code == 204


def _browser(app):
    g.pop("_login_user", None)
    return app.test_client()


def _sign_in(client, username="jody.d", password=PASSWORD):
    client.post("/firm/login", data={"business": "kigaliretail"})
    client.post("/kigaliretail/login/", data={"username": username, "password": password})
    return enter_code(client, "/firm")


def test_changing_the_password_signs_out_the_other_devices(app, make_user):
    make_user()
    phone, laptop = _browser(app), _browser(app)
    _sign_in(phone)
    g.pop("_login_user", None)
    _sign_in(laptop)
    g.pop("_login_user", None)
    assert phone.get("/kigaliretail/dashboard/").status_code == 200
    g.pop("_login_user", None)
    res = laptop.post("/firm/account/password", data={"current_password": PASSWORD, "new_password": "BrandNew-Pass-99",
                                                      "confirm_password": "BrandNew-Pass-99"})
    assert res.status_code == 302
    g.pop("_login_user", None)
    assert laptop.get("/kigaliretail/dashboard/").status_code == 200        # the device that changed it carries on
    g.pop("_login_user", None)
    res = phone.get("/kigaliretail/dashboard/")
    assert res.status_code == 302 and "/login/" in res.headers["Location"]     # the other one is signed out
    g.pop("_login_user", None)
    assert phone.get("/kigaliretail/dashboard/").status_code == 302


def test_the_administrator_resetting_a_password_signs_that_person_out(app, make_user):
    make_user()
    phone = _browser(app)
    _sign_in(phone)
    g.pop("_login_user", None)
    assert phone.get("/kigaliretail/dashboard/").status_code == 200
    user = User.query.filter_by(username="jody.d").one()
    user.set_password("Reset-By-Admin-1")
    db.session.commit()
    g.pop("_login_user", None)
    assert phone.get("/kigaliretail/dashboard/").status_code == 302


def test_personal_wrong_passwords_are_counted_in_the_database(app, client, person):  # noqa: F811
    for _ in range(5):
        client.post("/private/login", data={"email": P_EMAIL, "password": "nope"})
    assert RateHit.query.filter(RateHit.key.like("password:%")).one().count == 5
    res = client.post("/private/login", data={"email": P_EMAIL, "password": P_PASSWORD})
    assert b"Too many attempts" in res.data                                  # even the right password waits
    other = app.test_client()                                                 # another address may still try
    res = other.post("/private/login", data={"email": P_EMAIL, "password": P_PASSWORD},
                     environ_base={"REMOTE_ADDR": "10.0.0.7"})
    assert res.status_code == 302


def test_a_password_reset_lifts_the_personal_sign_in_pause(app, client, person):  # noqa: F811
    import re

    for _ in range(5):
        client.post("/private/login", data={"email": P_EMAIL, "password": "nope"})
    assert b"Too many attempts" in client.post("/private/login", data={"email": P_EMAIL, "password": P_PASSWORD}).data
    client.post("/private/forgot-password", data={"who": P_EMAIL})
    link = re.search(r"https?://[^/\s]+(/private/reset-password/[^\s\"<]+)", app.extensions["mail_outbox"][-1]["text"]).group(1)
    client.post(link, data={"new_password": "Another1234", "confirm_password": "Another1234"})
    assert RateHit.query.filter(RateHit.key.like("password:%")).count() == 0
    res = client.post("/private/login", data={"email": P_EMAIL, "password": "Another1234"})
    assert res.status_code == 302                                              # on to the emailed code


def test_only_the_sites_own_addresses_are_trusted_for_links():
    """Production: links in emails come from the request's host, so only the site's own hosts are accepted."""
    from app import trusted_hosts

    env = {"ALLOWED_HOSTS": "www.example.com, shop.example.com", "VERCEL_URL": "cwone-abc123.vercel.app"}
    assert trusted_hosts("https://cwone.vercel.app", env) == ["cwone.vercel.app", "www.example.com", "shop.example.com",
                                                              "cwone-abc123.vercel.app"]
    assert trusted_hosts("http://127.0.0.1:5000", {}) == []


def test_a_forged_host_is_refused(app):
    app.config["TRUSTED_HOSTS"] = ["cwone.vercel.app"]
    client = app.test_client()
    assert client.get("/", base_url="https://cwone.vercel.app").status_code == 200
    assert client.post("/private/forgot-password", data={"email": "a@example.com"},
                       base_url="https://evil.example").status_code == 400


def test_a_database_error_still_draws_the_error_page(app):
    """A missing column (a database from an older version) aborts the transaction: the 500 page must still be drawn,
    and the log says what to do."""
    from sqlalchemy.exc import ProgrammingError

    def broken():
        raise ProgrammingError("SELECT x", {}, Exception("column personal_users.timezone does not exist"))
    app.add_url_rule("/_broken", "broken_for_test", broken)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    res = app.test_client().get("/_broken")
    assert res.status_code == 500 and "Something went wrong on our side" in res.get_data(as_text=True)
