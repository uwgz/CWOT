"""Forgot the platform password: security questions one per page (/altar/recover), answers from the settings
(TestingConfig: Jean Habimana, 05-03-1990, Ghana, Jojo)."""
from app.models import PlatformAdmin
from tests.test_platform import EMAIL, PASSWORD, platform_sign_in

RIGHT = ["jean", "  HABIMANA ", "1990-03-05", "Ghána", "JOJO"]


def answer_all(client, answers, email=EMAIL):
    client.post("/altar/recover", data={"email": email})
    res = None
    for i, a in enumerate(answers, start=1):
        res = client.post(f"/altar/recover/{i}", data={"answer": a})
    return res


def test_right_answers_open_the_new_password_page(app, client):
    platform_sign_in(client)
    client.post("/altar/logout")
    client.post("/altar/recover", data={"email": EMAIL})
    page = client.get("/altar/recover/1").get_data(as_text=True)
    assert "What is your first name?" in page and "Question 1 of 5" in page
    assert client.get("/altar/recover/3").status_code == 302                        # one at a time, in order
    res = answer_all(client, RIGHT)
    assert res.status_code == 302 and "/altar/reset/" in res.headers["Location"]
    client.post(res.headers["Location"], data={"new_password": "Another123x", "confirm_password": "Another123x"})
    assert platform_sign_in(client, "Another123x").status_code == 302                # the email code still follows
    assert not PlatformAdmin.query.one().check_password(PASSWORD)
    assert any("security questions answered" in m["subject"] for m in app.extensions["mail_outbox"])


def test_wrong_answers_never_say_which_and_lock_after_three(app, client):
    platform_sign_in(client)
    client.post("/altar/logout")
    wrong = RIGHT[:-1] + ["Jo"]
    for left in (2, 1):
        res = answer_all(client, wrong)
        page = res.get_data(as_text=True)
        assert res.status_code == 422 and "don't match" in page and f"{left} more times" in page
        assert "nickname" not in page.lower()
    res = answer_all(client, wrong)
    assert "locked" in res.get_data(as_text=True).lower()
    res = answer_all(client, RIGHT)                                                   # even the right ones now
    assert res.status_code == 429
    assert sum("wrong security answers" in m["subject"] for m in app.extensions["mail_outbox"]) == 3


def test_a_wrong_email_looks_the_same(client):
    res = answer_all(client, RIGHT, email="someone@else.com")
    assert res.status_code == 422 and "don't match" in res.get_data(as_text=True)


def test_off_when_a_setting_is_empty(app, client):
    app.config["PLATFORM_ADMIN_NICKNAME"] = ""
    assert client.get("/altar/recover").status_code == 404
    assert b"security questions" not in client.get("/altar/forgot").data
