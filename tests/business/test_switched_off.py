"""Employees → Inactive (or Left): the person can't sign in, and is told why — only after the right password, so a
stranger guessing learns nothing. Switched off while signed in: signed out at the next page, with the reason."""
from flask import g

from app.extensions import db
from app.models import User
from tests.conftest import PASSWORD

OFF = "Your account is switched off. Ask your administrator to turn it back on."


def _switch_off(user_id):
    user = db.session.get(User, user_id)
    user.is_active_account = False
    db.session.commit()


def test_the_right_password_says_the_account_is_switched_off(client, make_user):
    make_user()
    marie = make_user(username="marie.u", name="Marie U")
    _switch_off(marie.id)
    client.post("/firm/login", data={"business": "kigaliretail"})
    page = client.post("/kigaliretail/login/", data={"username": "marie.u", "password": PASSWORD}).get_data(as_text=True)
    assert "switched off. Ask your administrator" in page
    wrong = client.post("/kigaliretail/login/", data={"username": "marie.u", "password": "Wrong-Pass-123"}).get_data(as_text=True)
    assert "Incorrect username or password." in wrong and "switched off" not in wrong       # a guess learns nothing


def test_switched_off_while_signed_in_signs_out_with_the_reason(client, make_user, sign_in):
    admin = make_user()
    sign_in()
    assert client.get("/kigaliretail/dashboard/").status_code == 200
    _switch_off(admin.id)
    g.pop("_login_user", None)
    res = client.get("/kigaliretail/dashboard/", follow_redirects=True)
    assert "switched off. Ask your administrator" in res.get_data(as_text=True)


def test_the_windows_app_says_it_too(client, make_user):
    from tests.test_api import API, api_sign_in, get

    make_user()
    marie = make_user(username="marie.u", name="Marie U")
    token = api_sign_in(client, "marie.u")
    _switch_off(marie.id)
    g.pop("_login_user", None)
    res = get(client, "/me", token)
    assert res.status_code == 401 and res.get_json()["message"] == OFF                     # signed out, told why
    g.pop("_login_user", None)
    res = client.post(f"{API}/auth/password", json={"business": "kigaliretail", "username": "marie.u", "password": PASSWORD})
    assert res.status_code == 403 and res.get_json()["message"] == OFF
