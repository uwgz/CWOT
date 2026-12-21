"""The Contact page: where we are, WhatsApp, and a message to the platform's administrator after "I am not a robot"
(three shapes in their outlines: app/utils/human_check.py). Our own email address is never shown."""
import time

import pytest

from app.utils import human_check, mail


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(human_check, "NOT_BEFORE_SECONDS", 0)          # (people need a moment; tests don't)


def answer_of(app, token):
    with app.app_context():
        return human_check._signer().loads(token)["answer"]


def pass_the_check(app, client):
    check = client.get("/contact/check").get_json()
    return client.post("/contact/check", json={"token": check["token"], "placed": answer_of(app, check["token"])})


def test_our_address_is_never_shown(app, client, quick, monkeypatch):
    monkeypatch.setitem(app.config, "CONTACT_PHONE", "+250 788 000 000")
    monkeypatch.setitem(app.config, "CONTACT_EMAIL", "hello@example.com")     # (Platform → Settings: where messages arrive)
    for path in ("/contact", "/", "/pricing", "/blog", "/product/sales"):
        page = client.get(path).get_data(as_text=True)
        assert app.config["CONTACT_EMAIL"] not in page and "mailto:" not in page, path
    assert pass_the_check(app, client).get_json() == {"ok": True}           # passing shows nothing either
    reach = client.post("/chat", json={"question": "Do you integrate with QuickBooks?"}).get_json()["reach"]
    assert "email" not in reach and app.config["CONTACT_EMAIL"] not in str(reach)
    page = client.get("/").get_data(as_text=True)
    assert "/contact?about=start" in page                                   # "Start your free month"
    assert client.get("/contact/write/start").status_code == 404           # (Gmail with our address: gone)
    assert client.post("/contact/email").status_code in (404, 405)


def test_the_page_shows_where_we_are_and_whatsapp(app, client, monkeypatch):
    plain = client.get("/contact").get_data(as_text=True)
    assert 'class="cx-btn cx-btn-wa"' not in plain and "maps?q=" not in plain     # nothing set: nothing shown
    monkeypatch.setitem(app.config, "CONTACT_PHONE", "+250 788 000 000")
    monkeypatch.setitem(app.config, "CONTACT_ADDRESS", "KG 11 Ave, Kigali")
    monkeypatch.setitem(app.config, "CONTACT_HOURS", "Monday to Saturday, 8:00 to 18:00")
    page = client.get("/contact").get_data(as_text=True)
    assert 'class="cx-btn cx-btn-wa"' in page and 'data-whatsapp="250788000000"' in page and "wa.me/250788000000" in page
    assert 'src="https://www.google.com/maps?q=KG%2011%20Ave%2C%20Kigali&' in page and "Monday to Saturday" in page


def test_three_shapes_in_their_outlines(app, client, quick):
    check = client.get("/contact/check").get_json()
    assert len(check["shapes"]) == len(check["outlines"]) == 3
    assert all("shape" not in s and s["path"].startswith("M") for s in check["shapes"])   # the page isn't told which is which
    right = answer_of(app, check["token"])
    wrong = dict(zip(right, list(right.values())[1:] + list(right.values())[:1]))
    assert client.post("/contact/check", json={"token": check["token"], "placed": wrong}).status_code == 400
    assert pass_the_check(app, client).get_json() == {"ok": True}


def test_a_check_works_once_and_not_too_fast(app, client, quick, monkeypatch):
    check = client.get("/contact/check").get_json()
    placed = answer_of(app, check["token"])
    assert client.post("/contact/check", json={"token": check["token"], "placed": placed}).status_code == 200
    assert client.post("/contact/check", json={"token": check["token"], "placed": placed}).status_code == 400   # used
    monkeypatch.setattr(human_check, "NOT_BEFORE_SECONDS", 1.5)                 # (the people's wait, back on)
    with app.test_request_context():
        token = human_check.new_check()["token"]
        assert human_check.passes(token, human_check._signer().loads(token)["answer"], now=time.time() + 0.2) == (False, "too fast")
        assert human_check.passes("made-up", {})[0] is False


def test_a_message_reaches_the_platform_administrator(app, client, quick, monkeypatch):
    monkeypatch.setitem(app.config, "MAIL_SERVER", "smtp.example.com")
    handed = []
    monkeypatch.setattr(mail, "_deliver", lambda settings, msg: (handed.append(msg), (True, None))[1])   # (nothing leaves)
    data = {"name": "Jean Habimana", "email": "jean@example.com", "about": "start",
            "message": "One Transport LTD would like to start the free month."}
    refused = client.post("/contact", data=data)
    assert refused.status_code == 422 and "not a robot" in refused.get_data(as_text=True)
    pass_the_check(app, client)
    sent = client.post("/contact", data=data)
    assert sent.status_code == 302 and "sent=1" in sent.headers["Location"]
    message = handed[-1]                                    # what went to the mail server (none kept in memory)
    assert message["To"] == app.config["PLATFORM_ADMIN_EMAIL"] and message["Reply-To"] == "jean@example.com"
    assert "One Transport LTD would like" in message.get_body(("plain",)).get_content() and "Thank you" in client.get(sent.headers["Location"]).get_data(as_text=True)


def test_robots_filling_the_hidden_field_send_nothing(app, client, quick):
    pass_the_check(app, client)
    before = len(app.extensions.get("mail_outbox", []))
    res = client.post("/contact", data={"name": "x", "email": "x@example.com", "about": "other", "message": "buy now buy now",
                                        "website": "http://spam.example"})
    assert res.status_code == 302 and len(app.extensions.get("mail_outbox", [])) == before


def test_a_message_that_could_not_be_sent_says_so(app, client, quick):
    pass_the_check(app, client)                                   # (email is off in tests: MAIL_SERVER is empty)
    res = client.post("/contact", data={"name": "Jean Habimana", "email": "jean@example.com", "about": "help",
                                        "message": "The receipts do not print."})
    assert res.status_code == 422 and "could not be sent" in res.get_data(as_text=True)
