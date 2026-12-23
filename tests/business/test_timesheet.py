"""Reports → Punch for administrators: the timesheet (punch in to punch out, nothing else) and setting a forgotten
clock-out."""
from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models import Attendance, AuditLog, Role, User
from app.routes.business.reports.timesheet import timesheet, today_summary
from app.utils.timezones import local_now, name_for, zone
from tests.test_api import api_sign_in, get
from tests.test_api_pages import post

PUNCH = "/kigaliretail/reports/punch/"


def _stretch(user, clock_in, clock_out=None, day=None):
    a = Attendance(business_id=user.business_id, user_id=user.id, user_name=user.full_name,
                   day=day or local_now(user, clock_in).date(), clock_in=clock_in, clock_out=clock_out)
    db.session.add(a)
    db.session.commit()
    return a


def test_hours_are_from_clocking_in_to_clocking_out(make_user):
    admin = make_user()
    eric = make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    now = datetime.now(timezone.utc)
    today = local_now(admin, now).date()
    start = datetime.combine(today - timedelta(days=1), datetime.min.time(), zone(name_for(admin)))
    _stretch(eric, start + timedelta(hours=8), start + timedelta(hours=12))           # yesterday: 4 h
    _stretch(eric, start + timedelta(hours=13), start + timedelta(hours=17, minutes=30))  # and 4 h 30
    _stretch(admin, start + timedelta(hours=9))                                         # never clocked out

    s = timesheet(admin, day=today - timedelta(days=1), now=now)
    rows = {r["name"]: r for r in s["rows"]}
    assert rows["Eric N"]["hours"] == "8 h 30 min" and rows["Eric N"]["times"] == 2 and rows["Eric N"]["status"] == "done"
    assert rows["Jody D"]["status"] == "missing" and rows["Jody D"]["hours"] == "0 min"   # no hours till it is set
    assert s["end"] == today and s["next"] is None and len(s["days"]) == 7 and s["days"][-1]["today"]
    yesterday = s["days"][-2]
    assert yesterday["hours"] == "8 h 30 min" and yesterday["share"] == 100 and yesterday["missing"]
    week = {w["name"]: w for w in s["week"]}
    assert week["Eric N"]["total"] == "8 h 30 min" and week["Jody D"]["total"] == "0 min"

    before = timesheet(admin, end=s["prev"], now=now)                                 # ‹ : the 7 days before
    assert before["end"] == today - timedelta(days=7) and before["next"] == today and not before["rows"]
    later = timesheet(admin, end=today + timedelta(days=5), now=now)                  # never a day after today
    assert later["end"] == today and later["day"] == today

    mine = timesheet(eric, day=today - timedelta(days=1), now=now)                    # staff: only themselves
    assert [r["name"] for r in mine["rows"]] == ["Eric N"] and mine["week"] == [] and not mine["everyone"]


def test_today_on_top(make_user):
    admin = make_user()
    eric = make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    now = datetime.now(timezone.utc)
    _stretch(eric, now - timedelta(minutes=50), now - timedelta(minutes=20))
    _stretch(admin, now - timedelta(minutes=10))
    team = today_summary(admin, now)
    assert team["team"] and team["clocked_in"] == 2 and team["working"] == 1 and team["clocked_out"] == 1
    own = today_summary(eric, now)
    assert not own["team"] and not own["working"] and own["last"] is not None and own["total"] == "30 min"


def test_an_administrator_sets_a_forgotten_clock_out(client, make_user, sign_in):
    admin = make_user()
    eric = make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    now = datetime.now(timezone.utc)
    yesterday = local_now(admin, now).date() - timedelta(days=1)
    tz = zone(name_for(admin))
    went_in = datetime.combine(yesterday, datetime.min.time(), tz) + timedelta(hours=8)
    a = _stretch(eric, went_in)
    sign_in()
    page = client.get(PUNCH).get_data(as_text=True)
    page = client.get(PUNCH + f"?day={yesterday.isoformat()}").get_data(as_text=True)
    assert "Set clock-out" in page and 'data-set-out="%d"' % a.id in page and 'id="timesheet"' in page

    url = f"/kigaliretail/reports/punch/{a.id}/clock-out"
    client.post(url, data={"at": (went_in - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")})      # before clocking in
    assert db.session.get(Attendance, a.id).clock_out is None
    client.post(url, data={"at": (went_in + timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M")})     # over a day later
    assert db.session.get(Attendance, a.id).clock_out is None

    client.post(url, data={"at": (went_in + timedelta(hours=9)).strftime("%Y-%m-%dT%H:%M")})
    done = db.session.get(Attendance, a.id)
    assert done.clock_out is not None and done.clock_out_by == "Jody D" and done.seconds() == 9 * 3600
    assert AuditLog.query.filter_by(action="attendance.set_clock_out").count() == 1
    page = client.get(PUNCH + f"?day={yesterday.isoformat()}").get_data(as_text=True)
    assert "out set by Jody D" in page and "9 h 00 min" in page

    client.post(url, data={"at": (went_in + timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M")})     # only once
    assert db.session.get(Attendance, a.id).seconds() == 9 * 3600


def test_today_and_staff_cannot_set_a_clock_out(client, make_user, sign_in):
    admin = make_user()
    make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    eric = User.query.filter_by(username="eric.n").one()
    now = datetime.now(timezone.utc)
    working = _stretch(eric, now - timedelta(minutes=30))              # still working today: not "forgotten"
    sign_in()
    client.post(f"/kigaliretail/reports/punch/{working.id}/clock-out",
                data={"at": local_now(admin, now).strftime("%Y-%m-%dT%H:%M")})
    assert db.session.get(Attendance, working.id).clock_out is None
    client.post("/firm/logout")
    sign_in(username="eric.n")
    assert client.post(f"/kigaliretail/reports/punch/{working.id}/clock-out", data={"at": ""}).status_code == 403
    assert "setOutModal" not in client.get(PUNCH).get_data(as_text=True)


def test_the_windows_app_sees_the_timesheet_and_sets_a_clock_out(client, make_user):
    admin = make_user()
    yesterday = local_now(admin).date() - timedelta(days=1)
    went_in = datetime.combine(yesterday, datetime.min.time(), zone(name_for(admin))) + timedelta(hours=8)
    a = _stretch(admin, went_in)
    token = api_sign_in(client)
    page = get(client, f"/punch?day={yesterday.isoformat()}", token).get_json()
    assert page["sheet"]["day"] == yesterday.isoformat() and len(page["sheet"]["days"]) == 7
    line = page["sheet"]["rows"][0]["stretches"][0]
    assert line["id"] == a.id and line["status"] == "missing" and line["out_min"] and line["out_max"]
    res = post(client, f"/web/reports/punch/{a.id}/clock-out", token,
               {"at": (went_in + timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M")}).get_json()
    assert res["ok"], res
    page = get(client, f"/punch?day={yesterday.isoformat()}", token).get_json()
    row = page["sheet"]["rows"][0]
    assert row["hours"] == "8 h 00 min" and row["stretches"][0]["set_by"] == "Jody D" and page["tiles"]["team"]
    assert post(client, f"/web/reports/punch/{a.id}/delete", token, {}).get_json()["ok"]
    assert Attendance.query.count() == 0
