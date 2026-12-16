"""Step 13: emails (always with a notification), return on investment, and "Forgot password?".

Tests never really send: without MAIL_SERVER every email is kept in app.extensions["mail_outbox"].
"""
import re
from datetime import date

from app.extensions import db
from app.models import Business, Employee, Notification, PlatformAdmin, Role, User
from app.routes.business.finance.services import pay_salary
from app.utils.mail import build_message, render_email
from tests.conftest import PASSWORD, enter_code
from tests.test_platform import EMAIL as PLATFORM_EMAIL, PASSWORD as PLATFORM_PASSWORD, new_business, platform_sign_in
from tests.business.test_sales import add_product


def outbox(app):
    return app.extensions.setdefault("mail_outbox", [])


def with_email(user, address):
    user.email = address
    db.session.commit()
    return user


def link_in(mail):
    return re.search(r"http://localhost(/\S+)", mail["text"]).group(1)


def test_email_looks_right_and_has_the_logo(app):
    with app.test_request_context():
        html, text = render_email(title="TD Bank is below zero", intro="The balance is -131.72", rows=[("Balance", "-131.72", True)],
                                  button=("Open in CountWell One", "/kigaliretail/finance/"), tone="danger")
        msg = build_message("a@example.com", "CountWell One: test", html, text)
    assert "BUILT AROUND YOUR SUCCESS" in html and "Important" in html and "cid:countwell-logo" in html
    assert "http://localhost/kigaliretail/finance/" in html and "Open in CountWell One: http://localhost/kigaliretail/finance/" in text
    parts = [p.get_content_type() for p in msg.walk()]
    assert "text/plain" in parts and "text/html" in parts and "image/png" in parts


def test_new_employee_gets_sign_in_details_by_email(app, client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/kigaliretail/employees/new", data={"first_name": "Marie", "last_name": "Uwera", "email": "marie@example.com",
                                        "phone": "", "job_title": "Cashier", "start_date": date.today().isoformat(),
                                        "salary": "300000", "access": "staff"})
    user = User.query.filter_by(username="marie.uwera").one()
    (mail,) = outbox(app)
    assert mail["to"] == "marie@example.com" and "marie.uwera" in mail["text"] and "kigaliretail" in mail["text"]
    password = re.search(r"Temporary password: (\S{12})", mail["text"]).group(1)
    note = Notification.query.filter_by(user_id=user.id).one()
    assert note.title == "Welcome to Kigali Retail" and password not in (note.title + (note.body or ""))   # never in the app


def test_reset_by_administrator_is_emailed(app, client, make_user, sign_in):
    boss = make_user()
    kevin = with_email(make_user(username="kevin.n", role=Role.STAFF, name="Kevin N"), "kevin@example.com")
    e = Employee(business_id=boss.business_id, user_id=kevin.id, first_name="Kevin", last_name="N", job_title="Cashier")
    db.session.add(e)
    db.session.commit()
    sign_in()
    client.post(f"/kigaliretail/employees/{e.id}/reset-password")
    (mail,) = outbox(app)
    assert mail["to"] == "kevin@example.com" and "new temporary password" in mail["subject"]
    assert Notification.query.filter_by(user_id=kevin.id, kind="account").count() == 1


def test_salary_email(app, make_user):
    boss = make_user()
    marie_user = with_email(make_user(username="marie.u", role=Role.STAFF, name="Marie Uwera"), "marie@example.com")
    marie = Employee(business_id=boss.business_id, user_id=marie_user.id, first_name="Marie", last_name="Uwera",
                     job_title="Cashier", salary=300000)
    db.session.add(marie)
    db.session.flush()
    pay_salary(boss, marie, period="2026-11", paid_on=date(2026, 11, 28), bonus=20000)
    db.session.commit()
    (mail,) = outbox(app)
    assert mail["to"] == "marie@example.com"
    assert "Paid now: 300,000 RWF" in mail["text"] and "Bonus: 20,000 RWF" in mail["text"]
    assert "Total received now: 320,000 RWF" in mail["text"] and "Still to be paid: Nothing" in mail["text"]


def test_low_stock_emails_admins_once(app, client, make_user, sign_in):
    boss = with_email(make_user(), "boss@example.com")
    aline = with_email(make_user(username="aline.u", role=Role.MANAGER, name="Aline U"), "aline@example.com")
    add_product(boss, name="Sugar 1kg", qty=3, min_level=10, sku="SUGA0001")
    sign_in()
    client.get("/kigaliretail/notifications/")
    client.get("/kigaliretail/notifications/")
    assert [m["to"] for m in outbox(app)] == ["boss@example.com"]          # admins by email, once
    assert Notification.query.filter_by(user_id=aline.id, kind="stock").count() == 1   # managers: notification only


def test_low_stock_is_noticed_when_a_sale_is_recorded(app, client, make_user, sign_in):
    from tests.business.test_sales import sale_data
    boss = with_email(make_user(), "boss@example.com")
    rice = add_product(boss, qty=12, min_level=10)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 5, 46000)]))
    assert any("Rice 50kg needs buying" in m["subject"] for m in outbox(app))


def test_return_on_investment_milestones(app, client, make_user, sign_in):
    boss = with_email(make_user(), "boss@example.com")
    sign_in()

    def income(category, amount):
        client.post("/kigaliretail/finance/income", data={"income-amount": str(amount), "income-occurred_on": date.today().isoformat(),
                                             "income-category": category, "income-party": "", "income-description": category})

    from app.models import OwnerLink

    db.session.add(Employee(business_id=boss.business_id, first_name="Aline", last_name="Uwase", job_title="Partner", salary=0))
    db.session.commit()
    aline = Employee.query.filter_by(first_name="Aline").one()
    client.post("/kigaliretail/settings/owners/add", data={"employee": str(aline.id), "since": date.today().isoformat()})
    client.post("/kigaliretail/finance/owners/receive", data={"owner": OwnerLink.query.one().code, "amount": "1000000"})
    assert not Notification.query.filter_by(kind="roi").count()
    income("Service fees", 600_000)                                       # profit 600,000 = 60%
    titles = sorted(n.title for n in Notification.query.filter_by(user_id=boss.id, kind="roi"))
    assert titles == ["You've earned back 25% of the money invested", "You've earned back 50% of the money invested"]
    assert len([m for m in outbox(app) if "return on investment" in m["subject"]]) == 2
    income("Service fees", 500_000)                                       # 110%
    assert Notification.query.filter_by(user_id=boss.id, kind="roi").count() == 4
    assert any("paid for itself" in m["text"] for m in outbox(app))


def test_platform_emails(app, client, make_user):
    platform_sign_in(client)
    client.post("/altar/businesses", data=new_business())
    business = Business.query.filter_by(username="kigalifresh").one()
    admin = User.query.filter_by(business_id=business.id).one()
    welcome = outbox(app)[-1]
    assert welcome["to"] == "marie@example.com" and "Kigali Fresh Ltd" in welcome["text"] and "kigalifresh" in welcome["text"]

    client.post(f"/altar/businesses/{business.id}/active")
    assert "switched off" in outbox(app)[-1]["subject"]
    client.post(f"/altar/businesses/{business.id}/active")
    assert "switched back on" in outbox(app)[-1]["subject"]
    client.post(f"/altar/businesses/{business.id}/reset-admin")
    assert "new temporary password" in outbox(app)[-1]["subject"]
    assert len(outbox(app)) == 4
    assert Notification.query.filter_by(user_id=admin.id).count() == 4     # every email is also a notification


def test_forgot_password_by_email(app, client, make_user):
    user = with_email(make_user(), "jody@example.com")
    client.post("/firm/login", data={"business": "kigaliretail"})
    res = client.post("/kigaliretail/login/forgot/", data={"who": "JODY@example.com"})
    assert b"Check your email" in res.data
    (mail,) = outbox(app)
    assert mail["to"] == "jody@example.com" and "reset your password" in mail["subject"]
    note = Notification.query.filter_by(user_id=user.id).one()
    assert "/login/reset/" not in (note.body or "") and note.link is None   # the link is only in the email

    client.post("/kigaliretail/login/forgot/", data={"who": "jody.d"})                  # again within 2 minutes: no second email
    assert len(outbox(app)) == 1

    path = link_in(mail)
    assert path.startswith("/kigaliretail/login/reset/") and client.get(path).status_code == 200
    assert client.get(path.replace("/kigaliretail/", "/huyeshop/")).status_code in (200, 302)   # another business: no use
    res = client.post(path, data={"new_password": "BrandNew123", "confirm_password": "BrandNew123"})
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/login/")
    assert "password was changed" in outbox(app)[-1]["subject"]
    assert b"work any more" in client.get(path).data                       # used once already
    res = client.post("/kigaliretail/login/", data={"username": "jody.d", "password": "BrandNew123"})
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/login/code/")   # the new password works
    assert enter_code(client).status_code == 302


def test_forgot_password_does_not_reveal_accounts(app, client, make_user):
    make_user(email=None)                                                 # no email address
    client.post("/firm/login", data={"business": "kigaliretail"})
    for who in ("jody.d", "nobody", "ghost@example.com"):
        assert b"Check your email" in client.post("/kigaliretail/login/forgot/", data={"who": who}).data
    assert outbox(app) == []
    assert client.get("/kigaliretail/login/reset/not-a-real-token").status_code == 200       # friendly "doesn't work" page
    assert client.post("/kigaliretail/login/reset/not-a-real-token",
                       data={"new_password": "x", "confirm_password": "x"}).status_code == 200


def test_forgot_needs_a_real_business(client):
    res = client.get("/nosuchshop/login/forgot/")
    assert res.status_code == 302 and res.headers["Location"].endswith("/firm/login")


def test_platform_forgot_password(app, client):
    platform_sign_in(client)
    client.post("/altar/logout")
    assert b"Check your email" in client.post("/altar/forgot", data={"who": PLATFORM_EMAIL}).data
    mail = outbox(app)[-1]
    assert mail["to"] == PLATFORM_EMAIL
    path = link_in(mail)
    client.post(path, data={"new_password": "Another123x", "confirm_password": "Another123x"})
    assert platform_sign_in(client, "Another123x").status_code == 302
    assert not PlatformAdmin.query.one().check_password(PLATFORM_PASSWORD)
    client.post("/altar/forgot", data={"who": "someone@else.com"})
    assert outbox(app)[-1]["to"] == PLATFORM_EMAIL and len([m for m in outbox(app) if "reset" in m["subject"]]) == 1


def test_changing_own_password_sends_a_warning(app, client, make_user, sign_in):
    with_email(make_user(), "jody@example.com")
    sign_in()
    client.post("/firm/account/password", data={"current_password": PASSWORD, "new_password": "Changed123x",
                                            "confirm_password": "Changed123x"})
    mail = outbox(app)[-1]
    assert mail["subject"] == "Kigali Retail: your password was changed"           # sent as the business
    assert "Kigali Retail" in mail["html"] and "BUILT AROUND" not in mail["html"]
    assert mail["html"].count("CountWell One") == 1 and "through <a href=" in mail["html"]   # only once, at the bottom, linked


def test_page_says_when_sign_in_details_were_not_emailed(client):
    """Email is off in tests, so the page must say so (and keep showing the details to copy)."""
    platform_sign_in(client)
    res = client.post("/altar/businesses", data=new_business())
    assert b"Not emailed to marie@example.com" in res.data and b"MAIL_SERVER is empty" in res.data
    assert b"Temporary password" in res.data
