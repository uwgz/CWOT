"""Announcements from CountWell One: written on the platform, read while signing in (businesses before the password, CountWell Personal before the code)."""
from datetime import date

from app.extensions import db
from app.models import Announcement
from tests.test_platform import platform_sign_in


def test_the_platform_writes_changes_and_removes_announcements(client):
    platform_sign_in(client)
    client.post("/altar/announcements", data={"kind": "coming", "title": "Receipts are here", "body": "Print one after every sale."})
    assert Announcement.query.count() == 0                                     # French is needed too
    client.post("/altar/announcements", data={"kind": "coming", "title": "Receipts are here", "body": "Print one after every sale.",
                                              "title_fr": "Les reçus sont là"})
    assert Announcement.query.count() == 0                                     # …the text too
    client.post("/altar/announcements", data={"kind": "coming", "title": "Receipts are here", "body": "Print one after every sale.",
                                              "title_fr": "Les reçus sont là", "body_fr": "Imprimez-en un après chaque vente."})
    a = Announcement.query.one()
    assert (a.kind, a.title, a.title_fr, a.starts_on, a.stopped_at) == ("coming", "Receipts are here", "Les reçus sont là", date.today(), None)
    assert "Receipts are here" in client.get("/altar/announcements").get_data(as_text=True)
    client.post("/altar/announcements", data={"id": str(a.id), "kind": "news", "title": "Receipts are here!", "title_fr": "Les reçus sont là !"})
    assert Announcement.query.one().title == "Receipts are here!"
    client.post("/altar/announcements", data={"id": str(a.id), "action": "stop"})
    assert not Announcement.query.one().showing() and Announcement.current() == []
    client.post("/altar/announcements", data={"id": str(a.id), "action": "show"})
    assert Announcement.query.one().showing()
    client.post("/altar/announcements", data={"id": str(a.id), "action": "delete"})
    assert Announcement.query.count() == 0


def test_announcements_show_after_the_business_username_only(client, make_user):
    make_user()
    # none: straight to the password, as before
    res = client.post("/firm/login", data={"business": "kigaliretail"})
    assert res.headers["Location"].endswith("/kigaliretail/login/")

    db.session.add(Announcement(kind="wish", title="Happy festival season!", body="Joy and good business."))
    from app.models.mixins import utcnow
    db.session.add(Announcement(kind="news", title="Old news", stopped_at=utcnow()))
    db.session.commit()
    res = client.post("/firm/login", data={"business": "kigaliretail"})
    assert res.headers["Location"].endswith("/kigaliretail/login/news/")
    page = client.get("/kigaliretail/login/news/").get_data(as_text=True)
    assert "Happy festival season!" in page and "Old news" not in page and 'href="/kigaliretail/login/"' in page

    # a visitor who didn't type a business username (a shared link) goes straight to the password step
    other = client.application.test_client()
    res = other.get("/kigaliretail/login/news/")
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/login/")


def test_announcements_in_french(client, make_user):
    make_user()
    db.session.add(Announcement(kind="news", title="Receipts are here", title_fr="Les reçus sont là"))
    db.session.commit()
    client.post("/language", data={"lang": "fr"})
    client.post("/firm/login", data={"business": "kigaliretail"})
    assert "Les reçus sont là" in client.get("/kigaliretail/login/news/").get_data(as_text=True)


def test_from_the_business_address_the_news_comes_after_the_password_and_the_code_is_still_needed(client, make_user):
    """A shared link (/kigaliretail/login/) skips the business-username step: the news is then shown once the
    password is right, before the code — and nobody is signed in until the code is typed."""
    from tests.conftest import PASSWORD

    make_user()
    db.session.add(Announcement(kind="news", title="Receipts are here"))
    db.session.commit()
    client.get("/kigaliretail/login/")
    res = client.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD})
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/login/news/?then=code")
    page = client.get("/kigaliretail/login/news/?then=code").get_data(as_text=True)
    assert "Receipts are here" in page and 'href="/kigaliretail/login/code/"' in page
    assert client.get("/kigaliretail/dashboard/").status_code == 302          # not signed in: the code is still needed
    # without a password just accepted, ?then=code shows nothing
    other = client.application.test_client()
    assert other.get("/kigaliretail/login/news/?then=code").status_code == 302
    # through step 1 the news comes before the password, and not again after it
    fresh = client.application.test_client()
    fresh.post("/firm/login", data={"business": "kigaliretail"})
    res = fresh.post("/kigaliretail/login/", data={"username": "jody.d", "password": PASSWORD})
    assert res.headers["Location"].endswith("/kigaliretail/login/code/")


def test_countwell_personal_sees_the_news_after_the_password_before_the_code(client):
    """CountWell Personal: the same announcements, once the password is right and before the code — and nobody is
    signed in until the code is typed. With none, straight to the code as before."""
    from app.models import PersonalUser
    from app.models.mixins import utcnow
    from tests.conftest import enter_code

    user = PersonalUser(name="Jean Habimana", email="jean@example.com")
    user.set_password("Jean-Test-12345")
    db.session.add(user)
    db.session.commit()
    res = client.post("/private/login", data={"email": "jean@example.com", "password": "Jean-Test-12345"})
    assert res.headers["Location"].endswith("/login/code/")                                  # no news: the code

    db.session.add(Announcement(kind="coming", title="Bug fixes", body="A rare crash is fixed."))
    db.session.add(Announcement(kind="news", title="Old news", stopped_at=utcnow()))
    db.session.commit()
    res = client.post("/private/login", data={"email": "jean@example.com", "password": "Jean-Test-12345"})
    username = db.session.get(PersonalUser, user.id).username
    assert res.headers["Location"].endswith(f"/{username}/login/news/")
    page = client.get(f"/{username}/login/news/").get_data(as_text=True)
    assert "Bug fixes" in page and "Old news" not in page and "Hello, Jean" in page
    assert f'href="/{username}/login/code/"' in page and "CountWell Personal" in page
    assert client.get(f"/{username}/dashboard").status_code == 302                         # not signed in yet
    assert enter_code(client, "/private").status_code == 302                                # the code still works

    from flask import g

    g.pop("_login_user", None)                       # (the tests share one app context: forget who was signed in)
    other = client.application.test_client()                                                # a link alone: no news
    res = other.get(f"/{username}/login/news/")
    assert res.status_code == 302 and res.headers["Location"].endswith("/private/login")
