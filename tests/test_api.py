"""The desktop app's API (/api/v1): sign-in with the emailed code, the token, the rules of the website."""
from datetime import timedelta

from flask import g

from app.extensions import db
from app.models import ApiToken, Role, User
from app.models.mixins import utcnow
from tests.conftest import PASSWORD, take_code

API = "/api/v1"
DESKTOP = "https://countwell.desktop"


def desktop(username="kigaliretail", person=None):
    """Give the business the Desktop app (its free month) and the person one of its codes: the API is the desktop
    app's (app/utils/features.py, app/utils/desktop_seats.py)."""
    from app.models import Business
    from app.utils import desktop_seats, features

    b = Business.query.filter_by(username=username).one()
    if not features.own_active(b, "desktop"):
        features.record("Test", b, "desktop", months=1, free=True)
    if person:
        user = User.query.filter_by(business_id=b.id, username=person).first()
        if user is not None and desktop_seats.seat_of(user) is None:
            free = desktop_seats.next_free(b)
            if free is None:
                desktop_seats.set_count(b, len(desktop_seats.codes(b)) + 1)
                free = desktop_seats.next_free(b)
            desktop_seats.give(user, b, free.id, user)
    db.session.commit()
    return b


def api_sign_in(client, username="jody.d", password=PASSWORD):
    """The three steps; returns the token."""
    desktop(person=User.normalize_username(username))
    g.pop("_login_user", None)
    res = client.post(f"{API}/auth/password", json={"business": "kigaliretail", "username": username, "password": password})
    assert res.status_code == 200, res.get_json()
    challenge = res.get_json()["challenge"]
    res = client.post(f"{API}/auth/code", json={"challenge": challenge, "code": take_code()})
    assert res.status_code == 200, res.get_json()
    return res.get_json()["token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def get(client, path, token):
    g.pop("_login_user", None)
    return client.get(API + path, headers=auth(token))


def test_sign_in_in_three_steps_then_the_token_opens_the_api(client, make_user):
    make_user()
    desktop()
    res = client.post(f"{API}/auth/business", json={"business": "KigaliRetail"})
    assert res.status_code == 200 and res.get_json()["business"]["name"] == "Kigali Retail"
    assert client.post(f"{API}/auth/business", json={"business": "nope"}).status_code == 404

    res = client.post(f"{API}/auth/password", json={"business": "kigaliretail", "username": "jody.d", "password": "wrong"})
    assert res.status_code == 401 and res.get_json()["error"] == "wrong_password"

    token = api_sign_in(client)
    assert token.startswith("cw1_")
    row = ApiToken.query.one()
    assert row.token_hash != token and token not in row.token_hash                 # only a hash is kept
    me = get(client, "/me", token).get_json()
    assert me["user"]["username"] == "jody.d" and me["business"]["username"] == "kigaliretail"
    dash = next(p for p in me["pages"] if p["key"] == "dashboard")
    assert dash["label"] == "Dashboard" and dash["group"] == 1 and dash["ready"] is True and "badge" in dash
    assert get(client, "/me", "cw1_madeup").status_code == 401
    g.pop("_login_user", None)
    assert client.get(f"{API}/me").status_code == 401


def test_a_wrong_code_counts_and_the_code_is_used_once(client, make_user):
    make_user()
    desktop(person="jody.d")
    res = client.post(f"{API}/auth/password", json={"business": "kigaliretail", "username": "jody.d", "password": PASSWORD})
    challenge = res.get_json()["challenge"]
    code = take_code()
    wrong = "000000" if code != "000000" else "111111"
    res = client.post(f"{API}/auth/code", json={"challenge": challenge, "code": wrong})
    assert res.status_code == 422 and "4 tries left" in res.get_json()["message"]
    assert client.post(f"{API}/auth/code", json={"challenge": challenge, "code": code}).status_code == 200
    assert client.post(f"{API}/auth/code", json={"challenge": challenge, "code": code}).status_code == 410


def test_a_website_cookie_never_signs_in_to_the_api(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.get("/kigaliretail/dashboard/").status_code == 200
    g.pop("_login_user", None)
    assert client.get(f"{API}/me").status_code == 401                          # signed in on the website: not here
    g.pop("_login_user", None)
    assert client.post(f"{API}/auth/logout").status_code == 401


def test_no_form_token_needed_but_only_the_desktop_app_may_call_from_a_page(app, client, make_user):
    make_user()
    desktop()
    app.config["WTF_CSRF_ENABLED"] = True
    assert client.post(f"{API}/auth/business", json={"business": "kigaliretail"}).status_code == 200
    res = client.options(f"{API}/me", headers={"Origin": DESKTOP, "Access-Control-Request-Method": "GET"})
    assert res.headers["Access-Control-Allow-Origin"] == DESKTOP and "Authorization" in res.headers["Access-Control-Allow-Headers"]
    res = client.options(f"{API}/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "Access-Control-Allow-Origin" not in res.headers
    assert "Access-Control-Allow-Origin" not in client.get("/", headers={"Origin": DESKTOP}).headers   # only the API


def test_dashboard_by_role(client, make_user):
    make_user()
    make_user(username="eric.n", role=Role.MANAGER, name="Eric N")
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    admin = get(client, "/dashboard?days=30", api_sign_in(client)).get_json()
    assert admin["money"] is True and admin["days"] == 30 and admin["kpis"]["profit"] == 0
    assert {"days": 7, "label": "7 days"} in admin["ranges"] and "labels" in admin["chart"]
    manager = get(client, "/dashboard", api_sign_in(client, "eric.n")).get_json()
    assert manager["money"] is False and manager["kpis"]["profit"] is None and manager["chart"]["income"] is None
    res = get(client, "/dashboard", api_sign_in(client, "kevin.n"))
    assert res.status_code == 403
    assert "dashboard" not in [p["key"] for p in get(client, "/me", api_sign_in(client, "kevin.n")).get_json()["pages"]]


def test_financial_goal_for_administrators(client, make_user):
    from datetime import date as _d

    from app.models import BusinessGoal

    user = make_user()
    make_user(username="eric.n", role=Role.MANAGER, name="Eric N")
    token = api_sign_in(client)
    empty = get(client, "/reports/goal", token).get_json()
    assert empty["set"] is False and empty["min_date"] and len(empty["recent"]) == 4
    assert get(client, "/dashboard", token).get_json()["goal"]["set"] is False
    db.session.add(BusinessGoal(business_id=user.business_id, amount=1_200_000, target_date=_d.today() + timedelta(days=365),
                                started_on=_d.today()))
    db.session.commit()
    full = get(client, "/reports/goal", token).get_json()
    assert full["set"] and full["amount"] == 1_200_000 and full["status"] == "income"
    assert full["month"]["net"] == 0 and full["checkpoints"][0]["current"] and "recent" in full
    assert get(client, "/reports/goal", api_sign_in(client, "eric.n")).status_code == 403
    assert get(client, "/dashboard", api_sign_in(client, "eric.n")).get_json()["goal"] is None


def test_sign_out_idle_and_password_change_end_the_token(client, make_user):
    user = make_user()
    token = api_sign_in(client)
    g.pop("_login_user", None)
    assert client.post(f"{API}/auth/logout", headers=auth(token)).status_code == 200
    assert get(client, "/me", token).status_code == 401

    token = api_sign_in(client)
    row = ApiToken.query.filter_by(revoked_at=None).one()
    row.last_used_at = utcnow() - timedelta(minutes=61)
    db.session.commit()
    res = get(client, "/me", token)
    assert res.status_code == 401 and "60 minutes" in res.get_json()["message"]

    token = api_sign_in(client)
    db.session.get(User, user.id).set_password("Changed-Elsewhere-9")
    db.session.commit()
    res = get(client, "/me", token)
    assert res.status_code == 401 and "password changed" in res.get_json()["message"]


def test_a_temporary_password_must_be_changed_first(client, make_user):
    make_user(must_change=True)
    token = api_sign_in(client)
    assert get(client, "/me", token).get_json()["user"]["must_change_password"] is True
    res = get(client, "/dashboard", token)
    assert res.status_code == 403 and res.get_json()["error"] == "must_change_password"
    g.pop("_login_user", None)
    res = client.post(f"{API}/account/password", headers=auth(token), json={"current": PASSWORD, "new": "short"})
    assert res.status_code == 422 and res.get_json()["field"] == "new"
    g.pop("_login_user", None)
    res = client.post(f"{API}/account/password", headers=auth(token), json={"current": PASSWORD, "new": "My-Own-Pass-2026"})
    assert res.status_code == 200 and res.get_json()["me"]["user"]["must_change_password"] is False
    assert get(client, "/dashboard", token).status_code == 200                   # the same app stays signed in


def test_the_desktop_gets_the_business_colours_and_its_own_picture(client, make_user):
    user = make_user()
    business = user.business
    business.color_primary = "#f97316"
    db.session.commit()
    token = api_sign_in(client)
    me = get(client, "/me", token).get_json()
    light, dark = me["business"]["css"]
    assert "--c-brand: #f97316;" in light and "--c-brand" in dark
    assert me["user"]["photo"] is False
    assert get(client, "/photo", token).status_code == 404                     # no picture yet
    g.pop("_login_user", None)
    assert client.get(f"{API}/photo").status_code == 401                       # never without the token
    data = get(client, "/dashboard", token).get_json()
    assert data["group"] == "day" and data["month_label"] and "net_last" in data["kpis"]
