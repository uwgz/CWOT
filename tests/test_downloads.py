"""The desktop app's codes: one per computer, agreed by the platform; the business's administrator gives each to one
person, for good; that person downloads from their profile and may sign in to the app (app/utils/desktop_seats.py,
app/routes/downloads.py). Nobody types or sees a whole code."""
from flask import g

from app.extensions import db
from app.models import Business, DownloadCode, FeaturePayment, Role, User
from app.routes import downloads
from app.utils import desktop_seats, features
from tests.conftest import PASSWORD
from tests.test_platform import platform_sign_in


def fake_github(monkeypatch):
    asset = {"id": 7, "name": "CountWellOne-win-Setup.exe"}
    feed = {"id": 8, "name": "releases.win.json"}
    monkeypatch.setattr(downloads, "releases", lambda: [{"tag_name": "v1.0.0", "published_at": "2026-12-06T10:00:00Z",
                                                          "assets": [asset, feed]}])
    monkeypatch.setattr(downloads, "asset_location", lambda a: (None, b'{"Assets": []}') if a["id"] == 8
                        else ("https://objects.githubusercontent.com/file?sig=x", None))


def shop(make_user, computers=2):
    """Kigali Retail with its administrator, a manager, and the Desktop app on `computers` computers."""
    admin = make_user()
    make_user(username="mia.m", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    b = admin.business
    features.record("Test", b, "desktop", months=1, free=True)
    desktop_seats.set_count(b, computers)
    db.session.commit()
    return b


def test_the_platform_sets_the_computers_when_giving_the_desktop_app(client, make_user):
    make_user()
    platform_sign_in(client)
    client.post("/altar/businesses/kigaliretail/features/desktop", data={"free": "1"})
    assert not FeaturePayment.query.count()                     # how many computers?
    client.post("/altar/businesses/kigaliretail/features/desktop", data={"free": "1", "seats": "10"})
    b = Business.query.filter_by(username="kigaliretail").one()
    codes = desktop_seats.codes(b)
    assert b.desktop_on and len(codes) == 10 == b.desktop_seats
    assert len({c.code_hash for c in codes}) == 10              # all different
    client.post("/altar/downloads/kigaliretail/computers", data={"seats": "4"})
    assert len(desktop_seats.codes(b)) == 4
    page = client.get("/altar/downloads").get_data(as_text=True)               # one row per business …
    assert "Kigali Retail" in page and "/altar/downloads/kigaliretail" in page
    page = client.get("/altar/downloads/kigaliretail").get_data(as_text=True)   # … its codes on its own page
    assert 'value="4"' in page and "Nobody yet" in page
    assert client.get("/altar/downloads/nosuchshop").status_code == 404


def test_the_administrator_gives_codes_one_by_one_for_good(client, make_user, sign_in):
    b = shop(make_user, computers=2)
    sign_in()
    page = client.get("/kigaliretail/settings/").get_data(as_text=True)
    first = desktop_seats.next_free(b)
    assert "0 of 2 given" in page and first.last4 in page
    client.post("/kigaliretail/settings/desktop/give", data={"code": first.id, "person": "mia.m"})
    mia = User.query.filter_by(username="mia.m").one()
    assert desktop_seats.seat_of(mia).id == first.id
    from app.models import Notification
    note = Notification.query.filter_by(user_id=mia.id, key=f"desktop-code:{first.id}").one()   # Mia is told …
    assert note.link == "/download"
    # the same person can't get a second one; a given code can't be given again
    client.post("/kigaliretail/settings/desktop/give", data={"code": desktop_seats.next_free(b).id, "person": "mia.m"})
    client.post("/kigaliretail/settings/desktop/give", data={"code": first.id, "person": "jody.d"})
    assert len(desktop_seats.given(b)) == 1
    # the administrator needs one too
    client.post("/kigaliretail/settings/desktop/give", data={"code": desktop_seats.next_free(b).id, "person": "jody.d"})
    assert len(desktop_seats.given(b)) == 2 and desktop_seats.next_free(b) is None
    assert "All codes are given" in client.get("/kigaliretail/settings/").get_data(as_text=True)
    platform_sign_in(client)
    res = client.post("/altar/downloads/kigaliretail/computers", data={"seats": "1"})
    assert len(desktop_seats.codes(b)) == 2                    # can't go below the given ones


def test_only_people_with_a_code_download_and_no_code_is_typed(client, make_user, sign_in, monkeypatch):
    fake_github(monkeypatch)
    b = shop(make_user)
    res = client.get("/firm/download")
    assert res.status_code == 302 and "/login" in res.headers["Location"]       # signed in only
    g.pop("_login_user", None)
    sign_in()
    assert client.get("/firm/download").status_code == 404                     # no code: nothing about downloads
    assert client.get("/firm/download/setup").status_code == 404
    assert client.get("/download").status_code == 404                          # (the old address is gone)
    assert b"Download for Windows" not in client.get("/kigaliretail/dashboard/").data
    jody = User.query.filter_by(username="jody.d").one()
    desktop_seats.give(jody, b, desktop_seats.next_free(b).id, jody)
    db.session.commit()
    page = client.get("/kigaliretail/dashboard/").get_data(as_text=True)          # in the account menu: a pop-up
    assert 'data-open-modal="downloadModal"' in page and 'id="downloadModal"' in page and "/firm/download/setup" in page and "Offline installer" not in page
    from app.models import Notification
    from app.routes.business.notifications.services import notify
    notify(b.id, [jody], kind="account", key="desktop-test", title="Desktop app", link="/download")
    db.session.commit()
    note = Notification.query.filter_by(key="desktop-test").one()
    res = client.get(f"/kigaliretail/notifications/{note.id}")                     # the notification opens the page
    assert res.status_code == 302 and res.headers["Location"].endswith("/firm/download")
    page = client.get("/firm/download").get_data(as_text=True)
    assert "Download the installer" in page and "/firm/download/offline" not in page
    assert client.get("/firm/download/offline").status_code == 404                # the installer only
    res = client.get("/firm/download/setup")
    assert res.status_code == 302 and "objects.githubusercontent.com" in res.headers["Location"]
    assert desktop_seats.seat_of(jody).uses == 1
    FeaturePayment.query.delete()                                # not renewed: nothing about downloads again
    db.session.commit()
    assert client.get("/firm/download").status_code == 404
    assert b"Download for Windows" not in client.get("/kigaliretail/dashboard/").data


def test_only_people_with_a_code_sign_in_to_the_desktop_app(client, make_user):
    from tests.conftest import take_code
    from tests.test_api import API

    b = shop(make_user)
    g.pop("_login_user", None)
    res = client.post(f"{API}/auth/password", json={"business": "kigaliretail", "username": "mia.m", "password": PASSWORD})
    assert res.status_code == 403 and res.get_json()["error"] == "no_desktop"
    res = client.post(f"{API}/auth/password", json={"business": "kigaliretail", "username": "mia.m", "password": "wrong"})
    assert res.status_code == 401                                  # who has a code isn't told before the password
    mia = User.query.filter_by(username="mia.m").one()
    desktop_seats.give(mia, b, desktop_seats.next_free(b).id, mia)
    db.session.commit()
    g.pop("_login_user", None)
    res = client.post(f"{API}/auth/password", json={"business": "kigaliretail", "username": "mia.m", "password": PASSWORD})
    assert res.status_code == 200
    take_code()


def test_installed_apps_find_their_updates(client, monkeypatch):
    fake_github(monkeypatch)
    res = client.get("/desktop/updates/releases.win.json?id=CountWellOne&localVersion=1.0.0")
    assert res.status_code == 200 and res.get_json() == {"Assets": []}
    assert client.get("/desktop/updates/nothing.nupkg").status_code == 404


def test_the_page_says_when_nothing_is_published_yet(client, make_user, sign_in, monkeypatch):
    monkeypatch.setattr(downloads, "releases", lambda: [])
    b = shop(make_user)
    jody = User.query.filter_by(username="jody.d").one()
    desktop_seats.give(jody, b, desktop_seats.next_free(b).id, jody)
    db.session.commit()
    sign_in()
    res = client.get("/firm/download/setup")
    assert res.status_code == 404 and b"isn&#39;t published yet" in res.data


def test_people_download_the_installer_as_cwo_exe(client, make_user, sign_in, monkeypatch):
    setup = {"id": 7, "name": "CountWellOne-win-Setup.exe"}
    cwo = {"id": 9, "name": "cwo.exe"}
    monkeypatch.setattr(downloads, "releases", lambda: [{"tag_name": "v1.0.1", "published_at": "2026-12-16T10:00:00Z",
                                                          "assets": [setup, cwo]}])
    monkeypatch.setattr(downloads, "asset_location", lambda a: (None, f"file {a['id']}".encode()))
    b = shop(make_user)
    jody = User.query.filter_by(username="jody.d").one()
    desktop_seats.give(jody, b, desktop_seats.next_free(b).id, jody)
    db.session.commit()
    sign_in()
    res = client.get("/firm/download/setup")
    assert res.data == b"file 9" and 'filename="cwo.exe"' in res.headers["Content-Disposition"]
    # a release made before cwo.exe existed: its installer, as it is named there
    monkeypatch.setattr(downloads, "releases", lambda: [{"tag_name": "v1.0.0", "assets": [setup]}])
    assert client.get("/firm/download/setup").data == b"file 7"
