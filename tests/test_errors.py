"""Error pages: every error says what happened and what to do next, in the right layout."""
from app.models import Role


def test_not_found_and_forbidden_pages(client, make_user, sign_in):
    res = client.get("/no-such-page")
    assert res.status_code == 404 and b"Page not found" in res.data and b"Sign in" in res.data
    make_user()
    make_user(username="marie.u", role=Role.STAFF, name="Marie U")
    sign_in(username="marie.u")
    res = client.get("/kigaliretail/finance/")
    assert res.status_code == 403 and b"You don&#39;t have access to this page" in res.data and b"Go back" in res.data


def test_method_not_allowed(client):
    res = client.get("/firm/logout")
    assert res.status_code == 405 and b"can&#39;t be done this way" in res.data


def test_json_callers_get_json(client):
    res = client.get("/no-such-page", headers={"Accept": "application/json"})
    assert res.status_code == 404 and res.is_json and res.json["error"] == "Page not found"


def test_expired_form(app, client, make_user, sign_in):
    make_user()
    sign_in()
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        res = client.post("/kigaliretail/finance/expense", data={"expense-amount": "100"})
    finally:
        app.config["WTF_CSRF_ENABLED"] = False
    assert res.status_code == 400 and b"This page expired" in res.data
