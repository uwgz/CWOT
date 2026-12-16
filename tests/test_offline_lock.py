"""Working offline: a paid feature (with the Desktop app), one person at a time goes offline (desktop app), everyone else
only views until they come back or an administrator ends the session (app/utils/offline_lock.py)."""
from datetime import date

from flask import g

from app.extensions import db
from app.models import Business, Notification, OfflineSession, Role, Transaction, User
from tests.test_api import API, api_sign_in, auth, get
from tests.test_api_pages import post
from tests.test_platform import new_business, platform_sign_in

EXPENSE = {"amount": 15000, "date": date.today().isoformat(), "category": "Transport & fuel", "description": "Moto"}


def offline_business(enabled=True):
    from app.utils import features

    b = Business.query.filter_by(username="kigaliretail").one()
    for key in ("desktop", "offline"):    # the platform turned the features on (their free month) …
        if not features.own_active(b, key):
            features.record("Test", b, key, months=1, free=True)
    b.offline_enabled = enabled or None   # … and the administrator turned it on (Settings)
    db.session.commit()
    return b


def test_offline_work_is_a_feature_the_platform_turns_on(client):
    platform_sign_in(client)
    client.post("/altar/businesses", data=new_business())
    b = Business.query.filter_by(username="kigalifresh").one()
    assert b.offline_mode is False                                              # online only by default
    client.post("/altar/businesses/kigalifresh/features/offline", data={"free": "1"})
    assert db.session.get(Business, b.id).offline_mode is False                 # needs the Desktop app first
    client.post("/altar/businesses/kigalifresh/features/desktop", data={"free": "1", "seats": "2"})
    client.post("/altar/businesses/kigalifresh/features/offline", data={"free": "1"})
    assert db.session.get(Business, b.id).offline_mode is True


def test_only_allowed_people_go_offline_and_only_one_at_a_time(client, make_user):
    make_user()
    make_user(username="mia.m", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    admin = api_sign_in(client)
    manager = api_sign_in(client, username="mia.m")
    assert post(client, "/offline/start", admin, {}).status_code == 403          # online-only business
    offline_business()
    assert get(client, "/me", manager).get_json()["offline"]["allowed"] is False
    assert post(client, "/offline/start", manager, {}).status_code == 403        # not allowed yet
    User.query.filter_by(username="mia.m").one().can_work_offline = True
    db.session.commit()
    me = get(client, "/me", manager).get_json()["offline"]
    assert me["mode"] and me["allowed"] and me["lock"] is None
    started = post(client, "/offline/start", manager, {"device": "Shop laptop"})
    assert started.status_code == 200 and started.get_json()["code"]
    assert post(client, "/offline/start", admin, {}).status_code == 423          # one at a time
    lock = get(client, "/me", admin).get_json()["offline"]["lock"]
    assert lock["by"] == "Mia M" and lock["mine"] is False and "working offline" in lock["message"]
    assert Notification.query.filter(Notification.key.like("offline-started:%")).count() == 1   # the administrator


def test_everyone_else_only_views_but_personal_things_still_work(client, make_user):
    make_user()
    make_user(username="mia.m", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    offline_business()
    admin = api_sign_in(client)
    manager = api_sign_in(client, username="mia.m")
    code = post(client, "/offline/start", admin, {}).get_json()["code"]

    # business records: refused for everyone, the offline person too (their work is on their computer)
    res = post(client, "/finance/expense", manager, EXPENSE)
    assert res.status_code == 423 and res.get_json()["offline"]["by"] == "Jody D"
    assert post(client, "/finance/expense", admin, EXPENSE).status_code == 423
    res = post(client, "/web/settings/share", manager, {"share_text": "x"})
    assert res.get_json()["ok"] is False and "working offline" in res.get_json()["error"]
    assert Transaction.query.count() == 0

    # personal things: still fine
    assert post(client, "/punch", manager, {"action": "in"}).status_code == 200
    assert post(client, "/web/account/timezone", manager, {"timezone": "Africa/Nairobi"}).get_json()["ok"]
    from app.models.business.message import EVERYONE
    from app.routes.business.messages.services import peer_code
    everyone = peer_code(Business.query.filter_by(username="kigaliretail").one().id, EVERYONE)
    assert post(client, f"/messages/{everyone}", manager, {"body": "I can still write"}).status_code in (200, 201)

    # the offline person's own changes, sent back with their session code, go through
    from flask import g
    g.pop("_login_user", None)
    res = client.post(f"{API}/finance/expense", headers={**auth(admin), "X-CW-Offline": code}, json=EXPENSE)
    assert res.status_code == 200, res.get_json()          # a sale or an expense recorded offline, sent back
    g.pop("_login_user", None)
    res = client.post(f"{API}/finance/expense", headers={**auth(manager), "X-CW-Offline": code}, json=EXPENSE)
    assert res.status_code == 423                          # the code is only good for the offline person
    g.pop("_login_user", None)
    res = client.post(f"{API}/web/settings/share", headers={**auth(admin), "X-CW-Offline": code}, json={"share_text": "Back"})
    assert res.get_json()["ok"], res.get_json()

    assert post(client, "/offline/status", admin, {"code": code}).get_json()["status"] == "active"
    assert post(client, "/offline/finish", admin, {"code": code, "sent": 1}).get_json()["status"] == "synced"
    assert post(client, "/finance/expense", manager, EXPENSE).status_code == 200    # open again
    assert Notification.query.filter(Notification.key.like("offline-ended:%")).count() == 1


def test_the_website_shows_the_lock_and_refuses_changes(client, make_user, sign_in):
    make_user()
    make_user(username="mia.m", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    offline_business()
    User.query.filter_by(username="mia.m").one().can_work_offline = True
    db.session.commit()
    manager = api_sign_in(client, username="mia.m")
    post(client, "/offline/start", manager, {})
    from flask import g
    g.pop("_login_user", None)                        # (tests share one `g`: the API's person isn't the website's)
    sign_in()
    page = client.get("/kigaliretail/finance/").get_data(as_text=True)
    assert 'data-offline-page="locked"' in page and "Mia M is working offline" in page
    messages = client.get("/kigaliretail/messages/").get_data(as_text=True)
    assert 'data-offline-page="open"' in messages
    res = client.post("/kigaliretail/finance/expense", data={"amount": "1000", "category": "Transport & fuel",
                                                             "description": "x", "occurred_on": date.today().isoformat()})
    assert res.status_code == 302 and Transaction.query.count() == 0
    assert "working offline" in client.get(res.headers["Location"]).get_data(as_text=True)


def test_an_administrator_ends_a_lost_session_and_nothing_is_sent(client, make_user, sign_in):
    make_user()
    make_user(username="mia.m", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    offline_business()
    User.query.filter_by(username="mia.m").one().can_work_offline = True
    db.session.commit()
    manager = api_sign_in(client, username="mia.m")
    code = post(client, "/offline/start", manager, {}).get_json()["code"]
    g.pop("_login_user", None)
    sign_in()
    assert b"End session" in client.get("/kigaliretail/settings/").data
    client.post("/kigaliretail/settings/offline/end")
    s = OfflineSession.query.one()
    assert s.status == "discarded" and s.ended_by_name == "Jody D"
    # the lost computer comes back: it asks first, and is told not to send anything
    status = post(client, "/offline/status", manager, {"code": code}).get_json()
    assert status["status"] == "discarded" and status["ended_by"] == "Jody D"
    assert post(client, "/offline/finish", manager, {"code": code}).status_code == 409
    assert Notification.query.filter(Notification.key.like("offline-discarded:%")).count() == 1


def test_admin_lets_a_manager_work_offline_from_employees(client, make_user, sign_in):
    from app.models import Employee

    make_user()
    mia = make_user(username="mia.m", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    db.session.add(Employee(business_id=mia.business_id, user_id=mia.id, first_name="Mia", last_name="M", job_title="Manager", salary=0))
    db.session.commit()
    offline_business()
    g.pop("_login_user", None)
    sign_in()
    emp = Employee.query.filter_by(user_id=mia.id).one()
    assert b"May not work offline" in client.get("/kigaliretail/employees/").data
    client.post(f"/kigaliretail/employees/{emp.ref}/offline", data={"allow": "1"})
    assert db.session.get(User, mia.id).can_work_offline is True
    client.post(f"/kigaliretail/employees/{emp.ref}/offline", data={"allow": ""})
    assert db.session.get(User, mia.id).can_work_offline is None


def test_the_administrator_turns_working_offline_on_and_chooses_who(client, make_user, sign_in):
    from app.models import Employee

    make_user()
    aline = make_user(username="aline.u", role=Role.STAFF, name="Aline Uwase", email="aline@example.com")
    db.session.add(Employee(business_id=aline.business_id, user_id=aline.id, first_name="Aline", last_name="Uwase",
                            job_title="Cashier", salary=0))
    db.session.commit()
    admin = api_sign_in(client)
    staff = api_sign_in(client, username="aline.u")
    g.pop("_login_user", None)
    sign_in()
    # online only (the platform's choice): the card says whom to ask, nobody can go offline
    assert b"is the Offline work feature" in client.get("/kigaliretail/settings/").data
    assert post(client, "/offline/start", admin, {}).status_code == 403
    # online and offline, but the administrator hasn't turned it on: still nobody, administrators included
    offline_business(enabled=False)
    page = client.get("/kigaliretail/settings/").get_data(as_text=True)
    assert "is the Offline work feature" not in page and "Allow working offline" in page     # the platform allowed it
    assert get(client, "/me", admin).get_json()["offline"]["allowed"] is False
    g.pop("_login_user", None)
    client.post("/kigaliretail/settings/offline", data={"enabled": "1"})
    assert Business.query.filter_by(username="kigaliretail").one().offline_enabled is True
    assert get(client, "/me", admin).get_json()["offline"]["allowed"] is True
    people = get(client, "/settings", admin).get_json()["offline"]["people"]
    assert [p["name"] for p in people] == ["Aline Uwase"] and people[0]["allowed"] is False
    assert get(client, "/me", staff).get_json()["offline"]["allowed"] is False
    g.pop("_login_user", None)                        # back on the website as the administrator
    client.post(f"/kigaliretail/employees/{people[0]['ref']}/offline", data={"allow": "1", "next": "settings"})
    assert get(client, "/me", staff).get_json()["offline"]["allowed"] is True       # staff can be allowed too
    # fully online again (nobody offline now)
    g.pop("_login_user", None)
    client.post("/kigaliretail/settings/offline", data={"enabled": ""})
    assert get(client, "/me", staff).get_json()["offline"]["allowed"] is False
