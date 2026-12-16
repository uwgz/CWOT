import html as html_module
import re

from app.extensions import db
from app.models import Employee, Role, User
from tests.conftest import PASSWORD, enter_code


def new_employee(**overrides):
    data = {"first_name": "Marie", "last_name": "Uwera", "email": "marie@example.com", "phone": "+250788000111",
            "job_title": "Cashier", "start_date": "2026-11-05", "salary": "350000", "access": Role.STAFF}
    data.update(overrides)
    return data


def shown_password(page):
    return html_module.unescape(re.search(rb"Temporary password</span><code>([^<]+)</code>", page).group(1).decode())


def test_add_employee_generates_login(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/employees/new", data=new_employee())
    assert res.status_code == 200 and b"Marie Uwera has been added" in res.data
    emp = Employee.query.filter_by(first_name="Marie").one()
    assert emp.salary == 350000 and emp.phone == "+250 788 000 111" and emp.job_title == "Cashier"
    assert emp.user.username == "marie.uwera" and emp.user.must_change_password and emp.display_status == "Invited"

    # The password shown once lets them sign in, and they must choose their own
    password = shown_password(res.data)
    client.post("/firm/logout")
    client.post("/firm/login", data={"business": "kigaliretail"})
    client.post("/kigaliretail/login/", data={"username": "marie.uwera", "password": password})
    res = enter_code(client)
    assert res.headers["Location"].endswith("/firm/account/password")


def test_generated_username_avoids_duplicates(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/employees/new", data=new_employee())
    client.post("/kigaliretail/employees/new", data=new_employee(email="marie.second@example.com"))
    usernames = sorted(u.username for u in User.query.filter(User.username.like("marie%")))
    assert usernames == ["marie.uwera", "marie.uwera2"]


def test_only_eight_fields_and_validation(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/employees/new", data=new_employee(first_name="", job_title="", salary=""))
    assert res.status_code == 422
    assert b"Required" in res.data and b"Enter the monthly salary" in res.data
    assert b'id="employeeModal" data-autofocus' in res.data
    assert b"Temporary password" not in res.data  # not asked in the form any more


def test_manager_cannot_create_administrator(client, make_user, sign_in):
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    sign_in(username="aline.u")
    assert client.post("/kigaliretail/employees/new", data=new_employee(access=Role.ADMIN)).status_code == 422
    assert User.query.filter_by(username="marie.uwera").first() is None


def test_staff_cannot_open_employees(client, make_user, sign_in):
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    sign_in(username="kevin.n")
    assert client.get("/kigaliretail/employees/").status_code == 403
    assert client.post("/kigaliretail/employees/new", data=new_employee()).status_code == 403


def test_change_username(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/employees/new", data=new_employee())
    emp = Employee.query.filter_by(first_name="Marie").one()
    assert client.post(f"/kigaliretail/employees/{emp.id}/username", data={"username": " Marie.U "}).status_code == 302
    db.session.refresh(emp.user)
    assert emp.user.username == "marie.u"
    res = client.post(f"/kigaliretail/employees/{emp.id}/username", data={"username": "jody.d"})
    assert res.status_code == 422 and b"already taken" in res.data


def test_reset_password(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/employees/new", data=new_employee())
    first_password = shown_password(res.data)
    emp = Employee.query.filter_by(first_name="Marie").one()
    res = client.post(f"/kigaliretail/employees/{emp.id}/reset-password")
    assert res.status_code == 200 and b"New temporary password for Marie Uwera" in res.data
    assert not emp.user.check_password(first_password) and emp.user.check_password(shown_password(res.data))


def test_cannot_touch_another_businesss_employee(client, make_user, sign_in):
    other = make_user(business="Kigali Agro", username="eric.n", name="Eric N")
    db.session.add(Employee(business_id=other.business_id, user_id=other.id, first_name="Eric", last_name="N", job_title="x"))
    db.session.commit()
    other_emp = Employee.query.filter_by(first_name="Eric").one()
    make_user()
    sign_in()
    assert client.post(f"/kigaliretail/employees/{other_emp.id}/reset-password").status_code == 404
    assert client.post(f"/kigaliretail/employees/{other_emp.id}/username", data={"username": "hacked"}).status_code == 404
    assert other.check_password(PASSWORD) and other.username == "eric.n"


def test_email_is_required_and_unique(client, make_user, sign_in):
    make_user()
    sign_in()
    res = client.post("/kigaliretail/employees/new", data=new_employee(email=""))
    assert res.status_code == 422 and b"Enter their email address" in res.data
    assert client.post("/kigaliretail/employees/new", data=new_employee(email="Marie@Example.com")).status_code == 200
    assert Employee.query.one().email == "marie@example.com"                 # saved in lower case
    res = client.post("/kigaliretail/employees/new", data=new_employee(first_name="Other", email="marie@example.com"))
    assert res.status_code == 422 and b"already uses this email" in res.data


def test_phone_saved_with_spaces(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/employees/new", data=new_employee(phone="0788123456"))
    assert Employee.query.one().phone == "+250 788 123 456"
    res = client.post("/kigaliretail/employees/new", data=new_employee(first_name="Bad", email="bad@example.com", phone="0788-12ab"))
    assert res.status_code == 422 and b"numbers only" in res.data


def test_format_phone():
    from app.utils.phone import format_phone, phone_problem

    for raw in ("0788123456", "788123456", "250788123456", "+250 788-123-456", "+250788123456"):
        assert format_phone(raw) == "+250 788 123 456", raw
    assert format_phone("+1 (415) 555-0123") == "+1 415 555 0123"      # other countries: kept as typed
    assert format_phone("") == ""
    assert phone_problem("12345") and phone_problem("07881x3456") and phone_problem("+250 788 123 456") is None


def test_change_status(client, make_user, sign_in):
    boss = make_user()
    sign_in()
    client.post("/kigaliretail/employees/new", data=new_employee())
    marie = Employee.query.one()
    kevin = Employee(business_id=boss.business_id, first_name="Kevin", last_name="N", job_title="Cashier", salary=1,
                     manager_id=marie.id)
    db.session.add(kevin)
    db.session.commit()

    client.post(f"/kigaliretail/employees/{marie.id}/status", data={"status": "inactive"})
    assert db.session.get(Employee, marie.id).user.is_active_account is False and marie.status == "active"
    client.post(f"/kigaliretail/employees/{marie.id}/status", data={"status": "left"})
    marie = db.session.get(Employee, marie.id)
    assert marie.status == "left" and marie.display_status == "Left" and not marie.user.is_active_account
    assert db.session.get(Employee, kevin.id).manager_id is None            # her team moved up
    client.post(f"/kigaliretail/employees/{marie.id}/status", data={"status": "active"})
    marie = db.session.get(Employee, marie.id)
    assert marie.status == "active" and marie.user.is_active_account


def test_status_rules(client, make_user, sign_in):
    make_user()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    sign_in(username="aline.u")
    boss = User.query.filter_by(username="jody.d").one()
    boss_emp = Employee(business_id=boss.business_id, user_id=boss.id, first_name="Jody", last_name="D", job_title="Owner", salary=1)
    db.session.add(boss_emp)
    db.session.commit()
    assert client.post(f"/kigaliretail/employees/{boss_emp.id}/status", data={"status": "left"}).status_code == 403  # manager can't touch an admin

    client.post("/firm/logout")
    sign_in()
    client.post(f"/kigaliretail/employees/{boss_emp.id}/status", data={"status": "left"})       # the only admin: refused
    assert db.session.get(Employee, boss_emp.id).status == "active"


def test_delete_employee_added_by_mistake(client, make_user, sign_in):
    boss = make_user()
    sign_in()
    client.post("/kigaliretail/employees/new", data=new_employee())
    marie = Employee.query.filter_by(first_name="Marie").one()
    user_id = marie.user_id
    kevin = Employee(business_id=boss.business_id, first_name="Kevin", last_name="N", job_title="Cashier", salary=1,
                     manager_id=marie.id)
    db.session.add(kevin)
    db.session.commit()
    page = client.get("/kigaliretail/employees/").get_data(as_text=True)
    assert f'action="/kigaliretail/employees/{marie.ref}/delete"' in page                 # in her ⋮ menu

    client.post(f"/kigaliretail/employees/{marie.ref}/delete")
    assert Employee.query.filter_by(first_name="Marie").first() is None
    assert db.session.get(User, user_id) is None                               # the sign-in account goes too
    assert db.session.get(Employee, kevin.id).manager_id is None              # her team moved up


def test_delete_refused_for_yourself_and_for_someone_with_records(client, make_user, sign_in):
    from datetime import date

    from app.models import Sale

    boss = make_user()
    sign_in()
    me = Employee(business_id=boss.business_id, user_id=boss.id, first_name="Jody", last_name="D", job_title="Owner", salary=1)
    db.session.add(me)
    client.post("/kigaliretail/employees/new", data=new_employee())
    marie = Employee.query.filter_by(first_name="Marie").one()
    db.session.add(Sale(business_id=boss.business_id, number=1, txn_no="S-INV-01", customer_name="Walk-in",
                        sold_on=date.today(), total=1000, created_by_id=marie.user_id))
    db.session.commit()

    client.post(f"/kigaliretail/employees/{me.ref}/delete")
    assert db.session.get(Employee, me.id) is not None
    res = client.post(f"/kigaliretail/employees/{marie.ref}/delete", follow_redirects=True)
    assert db.session.get(Employee, marie.id) is not None and b"Status" in res.data and b"sales" in res.data


def test_managers_cannot_delete(client, make_user, sign_in):
    make_user()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    sign_in()
    client.post("/kigaliretail/employees/new", data=new_employee())
    marie = Employee.query.filter_by(first_name="Marie").one()
    client.post("/firm/logout")
    sign_in(username="aline.u")
    assert client.post(f"/kigaliretail/employees/{marie.ref}/delete").status_code == 403


def test_last_seen_live_or_hours_ago_for_administrators_only(client, make_user, sign_in):
    from datetime import datetime, timedelta, timezone

    make_user()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    sign_in()
    client.post("/kigaliretail/employees/new", data=new_employee())
    marie = Employee.query.filter_by(first_name="Marie").one()
    page = client.get("/kigaliretail/employees/").get_data(as_text=True)
    assert "Last seen" in page and "Has not signed in yet" in page               # Marie hasn't signed in yet
    assert User.query.filter_by(username="jody.d").one().last_seen_at is not None   # using the app: noted

    marie.user.last_seen_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    db.session.commit()
    assert "Live: using the app now" in client.get("/kigaliretail/employees/").get_data(as_text=True)   # last 5 min

    marie.user.last_seen_at = datetime.now(timezone.utc) - timedelta(hours=30)
    db.session.commit()
    page = client.get("/kigaliretail/employees/").get_data(as_text=True)
    assert "1d 6h" in page and marie.user.seen_tone == "bad"                    # (in red)
    for minutes, label, tone in ((10, "10min", ""), (45, "45min", ""), (130, "2h10min", ""), (180, "3h", ""),
                                 (210, "3h30min", ""), (6 * 60, "6h", "warn"), (16 * 60, "16h", "bad"),
                                 (50 * 60, "2d 2h", "bad"), (48 * 60, "2d", "bad")):
        marie.user.last_seen_at = datetime.now(timezone.utc) - timedelta(minutes=minutes, seconds=20)
        assert (marie.user.seen_short, marie.user.seen_tone) == (label, tone), minutes

    client.post("/firm/logout")
    sign_in(username="aline.u")                                                  # a manager sees the page, not the column
    page = client.get("/kigaliretail/employees/").get_data(as_text=True)
    assert "Last seen" not in page and "1d 6h" not in page


def test_last_seen_shows_the_device_phone_or_computer(client, make_user, sign_in):
    from app.utils.session_guard import device_of_request

    admin = make_user()
    db.session.add(Employee(business_id=admin.business_id, user_id=admin.id, first_name="Jody", last_name="D",
                            job_title="Director", salary=0))      # (on the Employees page, so its Last seen shows)
    db.session.commit()
    sign_in()
    client.get("/kigaliretail/employees/", headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148"})
    assert db.session.get(User, admin.id).last_device == "phone"
    page = client.get("/kigaliretail/employees/", headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131"}).get_data(as_text=True)
    assert db.session.get(User, admin.id).last_device == "computer"                 # changed device: noted at once
    assert "On a computer" in page
    with client.application.test_request_context("/api/v1/me"):
        assert device_of_request() == "app"                                          # the Windows app
