"""Work reports: everyone except administrators sends daily and weekly reports; administrators choose the questions
and who fills them; reminders at 10 PM in each person's time zone."""
import json
from datetime import datetime, timezone
from io import BytesIO

from app.extensions import db
from app.models import Business, Notification, Role, WorkReport, WorkReportFile, WorkReportForm
from app.models.business.work_report import period_label, period_of
from app.routes.business.workreports.services import ensure_defaults, send_reminders

URL = "/kigaliretail/work-reports/"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200
MONDAY = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)              # 11:00 in Kigali


def setup(make_user, role=Role.STAFF):
    admin = make_user()
    staff = make_user(username="aline.u", role=role, name="Aline Uwase", email="aline@example.com")
    return admin, staff


def daily(business_id):
    return WorkReportForm.query.filter_by(business_id=business_id, frequency="daily").one()


def test_periods():
    day = MONDAY.date()
    assert period_of("daily", day) == "2026-11-16" and period_of("weekly", day) == "2026-W47"
    assert period_label("weekly", "2026-W47") == "Week of Nov 16, 2026"
    assert period_label("daily", "2026-11-16") == "Mon, Nov 16, 2026"


def test_every_business_gets_the_suggested_reports_once(app, make_user):
    admin = make_user()
    assert ensure_defaults(admin.business) is True
    assert ensure_defaults(admin.business) is False
    forms = WorkReportForm.query.filter_by(business_id=admin.business_id).all()
    assert sorted(f.frequency for f in forms) == ["daily", "weekly"] and all(f.everyone for f in forms)
    assert any("customers" in q["label"].lower() for f in forms for q in f.questions)


def test_an_employee_sends_a_report_and_can_change_it(client, make_user, sign_in):
    admin, staff = setup(make_user)
    sign_in(username="aline.u")
    page = client.get(URL).get_data(as_text=True)
    assert "Daily report" in page and "Weekly report" in page
    form = daily(staff.business_id)
    assert client.get(URL + form.code).status_code == 200

    empty = client.post(URL + form.code, data={})
    assert empty.status_code == 422 and b"answer" in empty.data.lower()

    res = client.post(URL + form.code, data={"q_d1": "Good", "q_d3": "Cooking oil ran out at noon."})
    assert res.status_code == 302
    report = WorkReport.query.one()
    assert report.user_id == staff.id and report.answers == {"d1": "Good", "d3": "Cooking oil ran out at noon."}

    client.post(URL + form.code, data={"q_d1": "Slow"})
    assert WorkReport.query.count() == 1 and WorkReport.query.one().answers == {"d1": "Slow"}
    assert client.get(URL + "r/" + report.code).status_code == 200


def test_a_photo_or_pdf_can_replace_typing(client, make_user, sign_in):
    admin, staff = setup(make_user)
    sign_in(username="aline.u")
    client.get(URL)
    form = daily(staff.business_id)
    res = client.post(URL + form.code, data={"files": [(BytesIO(PNG), "notebook.png"), (BytesIO(b"%PDF-1.4 x"), "day.pdf")]},
                      content_type="multipart/form-data")
    assert res.status_code == 302
    report = WorkReport.query.one()
    assert report.answers == {} and [f.filename for f in report.files] == ["notebook.png", "day.pdf"]
    got = client.get(URL + "file/" + report.files[0].code)
    assert got.status_code == 200 and got.mimetype == "image/png" and got.data == PNG

    fake = client.post(URL + form.code, data={"files": [(BytesIO(b"not a pdf"), "x.pdf")]}, content_type="multipart/form-data")
    assert fake.status_code == 422 and WorkReportFile.query.count() == 2
    exe = client.post(URL + form.code, data={"files": [(BytesIO(b"MZ"), "x.exe")]}, content_type="multipart/form-data")
    assert exe.status_code == 422


def test_administrators_dont_fill_reports_but_read_them(client, make_user, sign_in):
    admin, staff = setup(make_user)
    sign_in(username="aline.u")
    client.get(URL)
    form = daily(staff.business_id)
    client.post(URL + form.code, data={"q_d1": "Good"})
    report = WorkReport.query.one()
    client.post("/firm/logout")

    sign_in()
    page = client.get(URL).get_data(as_text=True)
    assert "Aline Uwase" in page and "New report" in page
    assert client.get(URL + form.code).status_code == 302            # to the editor, not the form
    assert client.get(URL + "r/" + report.code).status_code == 200


def test_people_only_see_their_own_reports(client, make_user, sign_in):
    admin, staff = setup(make_user)
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N", email="kevin@example.com")
    sign_in(username="aline.u")
    client.get(URL)
    client.post(URL + daily(staff.business_id).code, data={"q_d1": "Good", "files": [(BytesIO(PNG), "a.png")]},
                content_type="multipart/form-data")
    report = WorkReport.query.one()
    client.post("/firm/logout")
    sign_in(username="kevin.n")
    assert client.get(URL + "r/" + report.code).status_code == 404
    assert client.get(URL + "file/" + report.files[0].code).status_code == 404


def test_the_administrator_writes_a_report_for_chosen_people(client, make_user, sign_in):
    admin, staff = setup(make_user)
    kevin = make_user(username="kevin.n", role=Role.STAFF, name="Kevin N", email="kevin@example.com")
    sign_in()
    questions = [{"id": "q1", "kind": "number", "label": "Customers served", "required": True},
                 {"id": "q2", "kind": "choice", "label": "Weather", "required": False, "options": ["Sunny", "Rainy"]}]
    res = client.post(URL + "new", data={"title": "Market visit", "frequency": "weekly", "days": ["2", "4"]})   # step 1
    form = WorkReportForm.query.filter_by(title="Market visit").one()
    assert res.headers["Location"].endswith(f"?next={form.code}") and form.draft == "who" and not form.is_active
    page = client.get(URL + f"?next={form.code}").get_data(as_text=True)
    assert "Not finished" in page and '"step": "who"' in page                       # step 2 opens by itself
    bad = client.post(URL + f"{form.code}/step/who", data={"who": "chosen", "people": []})
    assert bad.status_code == 422 and b"Choose who fills" in bad.data
    client.post(URL + f"{form.code}/step/who", data={"who": "chosen", "people": [str(kevin.id), str(admin.id)]})
    assert client.post(URL + form.code + "/active").headers["Location"].endswith(f"?next={form.code}")  # a draft stays off
    res = client.post(URL + f"{form.code}/step/questions", data={"questions": json.dumps(questions)})       # the last step
    form = db.session.get(WorkReportForm, form.id)
    assert res.headers["Location"].endswith(URL) and form.draft is None and form.is_active
    assert form.days == [2] and [p.id for p in form.people] == [kevin.id]       # weekly: one day; never an administrator

    client.post(URL + form.code + "/active")
    assert db.session.get(WorkReportForm, form.id).is_active is False
    client.post(URL + form.code + "/delete")
    assert WorkReportForm.query.filter_by(title="Market visit").count() == 0


def test_staff_cant_change_the_reports(client, make_user, sign_in):
    admin, staff = setup(make_user, role=Role.MANAGER)
    sign_in(username="aline.u")
    client.get(URL)
    assert client.post(URL + "new", data={"title": "X", "frequency": "daily", "days": ["0"]}).status_code == 403
    assert client.post(URL + daily(staff.business_id).code + "/delete").status_code == 403


def test_reminders_at_10_pm_in_the_business_time_zone(app, make_user):
    admin, staff = setup(make_user)
    london = make_user(business="One Transport", username="eric.n", role=Role.STAFF, name="Eric N", email="eric@example.com")
    london.business.timezone = "Europe/London"                               # (its administrator set it)
    db.session.commit()

    at = datetime(2026, 11, 16, 20, 30, tzinfo=timezone.utc)                 # 22:30 in Kigali, 20:30 in London
    assert send_reminders(at) == 1
    note = Notification.query.filter_by(user_id=staff.id).one()
    assert note.kind == "report" and "Daily report" in note.title
    assert any(m["to"] == "aline@example.com" for m in app.extensions["mail_outbox"])
    assert send_reminders(at) == 0                                           # once per report
    assert Notification.query.filter_by(user_id=admin.id).count() == 0       # administrators don't fill reports

    later = datetime(2026, 11, 16, 22, 5, tzinfo=timezone.utc)               # 22:05 in London
    assert send_reminders(later) == 1 and Notification.query.filter_by(user_id=london.id).count() == 1


def test_no_reminder_once_the_report_is_sent(app, make_user):
    admin, staff = setup(make_user)
    business = db.session.get(Business, staff.business_id)
    ensure_defaults(business)
    form = daily(business.id)
    db.session.add(WorkReport(business_id=business.id, form_id=form.id, user_id=staff.id, user_name=staff.full_name,
                              period="2026-11-16", code="sentalready", answers={"d1": "Good"}))
    db.session.commit()
    assert send_reminders(datetime(2026, 11, 16, 20, 30, tzinfo=timezone.utc)) == 0


def test_only_an_administrator_sets_the_time_zone_one_for_the_whole_business(client, make_user, sign_in):
    admin, staff = setup(make_user, role=Role.MANAGER)
    sign_in(username="aline.u")
    assert client.post("/firm/account/timezone", data={"timezone": "Africa/Nairobi"}).status_code == 404   # (gone)
    assert client.post("/kigaliretail/employees/aline.u/timezone", data={"timezone": "Europe/Paris"}).status_code == 404
    assert client.post("/kigaliretail/settings/timezone", data={"timezone": "Africa/Kampala"}).status_code == 403
    page = client.get("/kigaliretail/dashboard/").get_data(as_text=True)
    assert "isn’t set yet" in page and "Use it" not in page                  # told, can't set it
    client.post("/firm/logout")

    sign_in()
    page = client.get("/kigaliretail/dashboard/").get_data(as_text=True)
    assert "Set your business’s time zone" in page and "Use it" in page
    assert client.post("/kigaliretail/settings/timezone", data={"timezone": "Mars/Base"}).status_code == 302
    assert db.session.get(Business, staff.business_id).timezone is None
    client.post("/kigaliretail/settings/timezone", data={"timezone": "Africa/Kampala"})
    assert db.session.get(Business, staff.business_id).timezone == "Africa/Kampala"
    assert "Set your business’s time zone" not in client.get("/kigaliretail/dashboard/").get_data(as_text=True)


def test_records_are_dated_in_the_business_time_zone(app, make_user):
    """1 AM on 20 Dec in Kigali is still 19 Dec in UTC: the business's day is the 20th."""
    from app.utils.timezones import business_today

    admin = make_user()
    late = datetime(2026, 12, 19, 23, 30, tzinfo=timezone.utc)
    admin.business.timezone = "Africa/Kigali"
    assert business_today(admin.business, now=late).isoformat() == "2026-12-20"
    admin.business.timezone = "America/Edmonton"
    assert business_today(admin.business, now=late).isoformat() == "2026-12-19"
    with app.test_request_context(headers={"X-CW-TZ": "Asia/Tokyo"}):        # not set: the browser's / computer's
        admin.business.timezone = None
        assert business_today(admin.business, now=late).isoformat() == "2026-12-20"


def test_one_reports_item_in_the_sidebar(client, make_user, sign_in):
    admin, staff = setup(make_user)
    sign_in(username="aline.u")                                             # staff: Reports opens their work reports
    page = client.get(URL).get_data(as_text=True)
    assert 'href="/kigaliretail/work-reports/"' in page and 'href="/kigaliretail/reports/"' not in page
    client.post("/firm/logout")
    sign_in()                                                               # administrators: two tabs
    page = client.get("/kigaliretail/reports/").get_data(as_text=True)
    assert "Business reports" in page and 'href="/kigaliretail/work-reports/"' in page and 'id="reportModal"' in page
