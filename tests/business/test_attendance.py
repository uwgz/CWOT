"""Clock in / clock out on the Dashboard (Sales for staff), and Reports → Attendance."""
from datetime import date, datetime, timedelta, timezone
from io import BytesIO

from openpyxl import load_workbook

from app.extensions import db
from app.models import Attendance, Role
from app.routes.business.reports.data import attendance_sections

PUNCH = "/kigaliretail/reports/punch/"


def test_clock_in_then_out_on_punch(client, make_user, sign_in):
    make_user()
    sign_in()
    page = client.get(PUNCH).get_data(as_text=True)
    assert "Not clocked in yet today" in page and "Clock in" in page

    res = client.post(PUNCH, data={"action": "in"})
    assert res.status_code == 302 and res.headers["Location"].endswith(PUNCH)
    row = Attendance.query.one()
    assert row.user_name == "Jody D" and row.clock_out is None
    page = client.get(PUNCH).get_data(as_text=True)
    assert "Clocked in since" in page and "Clock out" in page and "Working now" in page

    client.post(PUNCH, data={"action": "in"})              # an old page tapped again: nothing changes
    assert Attendance.query.count() == 1 and Attendance.query.one().clock_out is None

    client.post(PUNCH, data={"action": "out"})
    assert Attendance.query.one().clock_out is not None
    assert "You are clocked out" in client.get(PUNCH).get_data(as_text=True)

    client.post(PUNCH, data={"action": "in"})              # back from lunch: a second stretch
    assert Attendance.query.count() == 2


def test_staff_punch_tab_and_no_business_reports(client, make_user, sign_in):
    make_user()
    make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    sign_in(username="eric.n")
    page = client.get("/kigaliretail/work-reports/").get_data(as_text=True)
    assert "Punch" in page and "Business reports" not in page                # staff: Work reports and Punch tabs
    client.post(PUNCH, data={"action": "in"})
    assert Attendance.query.one().user_name == "Eric N"
    assert client.get("/kigaliretail/reports/").status_code == 403


def test_reminder_once_a_day_until_clocked_in(client, make_user, sign_in):
    make_user()
    sign_in()                                               # (signing in opens the Dashboard: the reminder is shown)
    with client.session_transaction() as s:
        assert s.pop("clock_reminded")
    assert 'id="clockReminder"' in client.get("/kigaliretail/dashboard/").get_data(as_text=True)   # first page today
    assert 'id="clockReminder"' not in client.get("/kigaliretail/dashboard/").get_data(as_text=True)   # once
    with client.session_transaction() as s:
        s.pop("clock_reminded")
    client.post(PUNCH, data={"action": "in"})
    assert 'id="clockReminder"' not in client.get("/kigaliretail/dashboard/").get_data(as_text=True)   # clocked in


def test_attendance_report(client, make_user, sign_in):
    user = make_user()
    eric = make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    day1, day2 = date.today() - timedelta(days=2), date.today() - timedelta(days=1)
    at = lambda d, h, m=0: datetime(d.year, d.month, d.day, h - 2, m, tzinfo=timezone.utc)   # Kigali = UTC+2
    db.session.add_all([
        Attendance(business_id=user.business_id, user_id=user.id, user_name="Jody D", day=day1, clock_in=at(day1, 8), clock_out=at(day1, 12)),
        Attendance(business_id=user.business_id, user_id=user.id, user_name="Jody D", day=day1, clock_in=at(day1, 13), clock_out=at(day1, 17, 30)),
        Attendance(business_id=user.business_id, user_id=eric.id, user_name="Eric N", day=day2, clock_in=at(day2, 9)),   # forgot
    ])
    db.session.commit()

    by_day, by_person = attendance_sections(user.business_id, day1, date.today() + timedelta(days=1))
    rows = {(r[0], r[1]): r for r in by_day.rows if isinstance(r, list)}
    assert rows[(day1, "Jody D")][2:] == ["08:00", "17:30", "8:30", "2 times in"]
    assert rows[(day2, "Eric N")][3:] == ["", "0:00", "No clock-out"]
    people = {r[0]: r for r in by_person.rows}
    assert people["Jody D"][1:] == [1, "8:30", "8:30", 0] and people["Eric N"][4] == 1

    sign_in()
    res = client.get("/kigaliretail/reports/download", query_string={"report": "attendance", "format": "xlsx", "period": "all"})
    assert res.status_code == 200 and load_workbook(BytesIO(res.data)).sheetnames


def test_required_clock_in_covers_every_page_until_clocked_in(client, make_user, sign_in):
    from app.models import Business

    make_user()
    make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    sign_in()
    client.post("/kigaliretail/settings/clock-in", data={"required": "1"})
    assert Business.query.one().clock_in_required
    client.post("/firm/logout")

    sign_in(username="eric.n")
    for _ in range(2):                                     # every page, not once
        page = client.get("/kigaliretail/sales/").get_data(as_text=True)
        assert 'data-mode="required"' in page
    assert 'id="clockReminder"' not in client.get(PUNCH).get_data(as_text=True)   # not on Punch itself
    client.post(PUNCH, data={"action": "in"})
    assert 'id="clockReminder"' not in client.get("/kigaliretail/sales/").get_data(as_text=True)


def test_only_administrators_change_the_clock_in_rule(client, make_user, sign_in):
    make_user()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    sign_in(username="aline.u")
    assert client.post("/kigaliretail/settings/clock-in", data={"required": "1"}).status_code == 403


def test_everyone_table_for_administrators_only(client, make_user, sign_in):
    make_user()                                             # Jody D, administrator
    make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    make_user(username="mia.k", role=Role.MANAGER, name="Mia K")
    sign_in(username="eric.n")
    client.post(PUNCH, data={"action": "in"})
    page = client.get(PUNCH).get_data(as_text=True)
    assert 'id="everyone"' not in page                      # staff: only their own days
    client.post("/firm/logout")
    sign_in(username="mia.k")
    assert 'id="everyone"' not in client.get(PUNCH).get_data(as_text=True)    # managers neither
    assert client.post(PUNCH + "range", data={"range": "30"}).status_code == 403
    client.post("/firm/logout")

    eric = Attendance.query.one()                           # an older day Eric never clocked out of
    db.session.add(Attendance(business_id=eric.business_id, user_id=eric.user_id, user_name="Eric N",
                              day=eric.day - timedelta(days=3), clock_in=eric.clock_in - timedelta(days=3)))
    db.session.commit()
    sign_in()
    page = client.get(PUNCH).get_data(as_text=True)
    assert 'id="everyone"' in page and 'data-person="Eric N"' in page and "@eric.n" in page
    assert "Working now" in page and "No clock-out" in page and "Staff" in page

    res = client.post(PUNCH + "range", data={"range": "7"})
    assert res.status_code == 302 and res.headers["Location"].endswith(PUNCH + "#everyone")
    with client.session_transaction() as s:
        assert s["punch_range"] == 7
    client.post(PUNCH + "range", data={"range": "5000"})   # not one of the choices: the default
    with client.session_transaction() as s:
        assert s["punch_range"] == 14


def test_attendance_link_opens_the_report_popup(client, make_user, sign_in):
    make_user()
    sign_in()
    page = client.get("/kigaliretail/reports/?report=attendance").get_data(as_text=True)
    assert 'id="reportModal" data-autofocus' in page and 'value="attendance" data-text' in page
    assert 'id="reportModal" hidden' in client.get("/kigaliretail/reports/").get_data(as_text=True)


def test_an_administrator_deletes_a_clock_in_and_others_cannot(client, make_user, sign_in):
    """Punch → Everyone: each line has a Delete button (administrators only); it is kept in the activity log."""
    from app.models.business.audit import AuditLog

    make_user()
    make_user(username="eric.n", role=Role.MANAGER, name="Eric N")
    sign_in(username="eric.n")
    client.post(PUNCH, data={"action": "in"})
    row = Attendance.query.one()
    assert client.post(f"/kigaliretail/reports/punch/{row.id}/delete").status_code == 403     # a manager: no
    client.post("/firm/logout")

    sign_in()
    page = client.get(PUNCH).get_data(as_text=True)
    assert f"/reports/punch/{row.id}/delete" in page and "Delete this clock-in?" in page
    res = client.post(f"/kigaliretail/reports/punch/{row.id}/delete")
    assert res.status_code == 302 and res.headers["Location"].endswith("#everyone")
    assert Attendance.query.count() == 0
    assert AuditLog.query.filter_by(action="attendance.delete").one().details.startswith("Eric N")
    assert client.post("/kigaliretail/reports/punch/999/delete").status_code == 404
