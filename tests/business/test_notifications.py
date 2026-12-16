from datetime import date

from app.extensions import db
from app.models import Employee, Notification, Role
from app.routes.business.finance.services import pay_salary
from tests.business.test_sales import add_product


def test_low_stock_alert_goes_to_managers_once(client, make_user, sign_in):
    boss = make_user()
    kevin = make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    add_product(boss, name="Sugar 1kg", qty=3, min_level=10, sku="SUGA0001")
    sign_in()
    client.get("/kigaliretail/notifications/")
    client.get("/kigaliretail/notifications/")                                  # visiting again doesn't duplicate
    notes = Notification.query.filter_by(user_id=boss.id).all()
    assert [n.kind for n in notes] == ["stock"]
    assert b"Sugar 1kg is running low" in client.get("/kigaliretail/notifications/").data

    res = client.get(f"/kigaliretail/notifications/{notes[0].id}")
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/stock/")
    assert db.session.get(Notification, notes[0].id).read_at is not None
    client.post("/kigaliretail/notifications/read-all")
    assert Notification.query.filter_by(user_id=boss.id, read_at=None).count() == 0
    assert Notification.query.filter_by(user_id=kevin.id).count() == 0     # staff don't get stock alerts


def test_cannot_open_someone_elses_notification(client, make_user, sign_in):
    boss = make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    note = Notification(business_id=boss.business_id, user_id=boss.id, kind="info", key="x", title="Secret")
    db.session.add(note)
    db.session.commit()
    sign_in(username="kevin.n")
    assert client.get(f"/kigaliretail/notifications/{note.id}").status_code == 404


def test_employee_is_told_their_salary_was_paid(app, make_user):
    boss = make_user()
    marie_user = make_user(username="marie.u", role=Role.STAFF, name="Marie Uwera")
    marie = Employee(business_id=boss.business_id, user_id=marie_user.id, first_name="Marie", last_name="Uwera",
                     job_title="Cashier", salary=300000)
    db.session.add(marie)
    db.session.flush()
    pay_salary(boss, marie, period="2026-11", paid_on=date(2026, 11, 20), amount=100000)       # a part first
    db.session.commit()
    note = Notification.query.filter_by(user_id=marie_user.id).one()
    assert note.title == "Part of your November 2026 salary was paid" and "200,000 RWF still to be paid" in note.body
    mail = app.extensions["mail_outbox"][-1]
    assert "Still to be paid: 200,000 RWF" in mail["text"] and "Paid so far for November 2026: 100,000 RWF" in mail["text"]
    pay_salary(boss, marie, period="2026-11", paid_on=date(2026, 11, 28))                      # the rest
    db.session.commit()
    note = Notification.query.filter_by(user_id=marie_user.id).order_by(Notification.id.desc()).first()
    assert note.kind == "salary" and note.title == "Your November 2026 salary is fully paid" and "fully paid" in note.body
    assert "200,000 RWF" in note.body
