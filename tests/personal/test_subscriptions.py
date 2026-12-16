"""CountWell Personal pays a subscription too — the same rules as a business: the first month is free, the platform
records payments by hand, an unpaid month switches the account off on the 1st, reminders from the 25th."""
from datetime import date

from flask import g

from app.extensions import db
from app.models import PersonalNotification, PersonalSubscriptionPayment, PersonalUser, PlatformNotification
from app.models.subscription import add_months, month_key
from app.routes.platform.subscriptions import (check_subscriptions, personal_status, record_personal_payment)
from tests.personal.test_pages import EMAIL, PASSWORD, person, signed_in  # noqa: F401  (fixtures)
from tests.test_platform import platform_sign_in

THIS = month_key(date.today())
NEXT = add_months(THIS, 1)


def first_day(key):
    return date(int(key[:4]), int(key[5:]), 1)


def pay(client, user, **overrides):
    data = {"business": f"p{user.id}", "months": "1", "start_month": NEXT, "amount": "5",
            "paid_on": date.today().isoformat(), "method": "Mobile money", "note": "", "back": "personal"}
    data.update(overrides)
    return client.post("/altar/subscriptions/pay", data=data)


def test_the_first_month_is_free_and_next_month_is_due(person):
    st = personal_status(person)
    assert st["covers_this"] and not st["covers_next"] and st["state"] == "due" and st["fee"] == 500      # 5 USD, in cents


def test_platform_records_a_personal_payment(app, client, person):
    platform_sign_in(client)
    res = pay(client, person)
    assert res.status_code == 302 and res.headers["Location"].endswith("/altar/personal")
    payment = PersonalSubscriptionPayment.query.one()
    assert payment.amount == 500 and payment.start_month == NEXT and payment.recorded_by_label == "platform@example.com"
    assert personal_status(db.session.get(PersonalUser, person.id))["state"] == "paid"
    assert any(m["to"] == EMAIL and "payment received" in m["subject"] for m in app.extensions["mail_outbox"])
    assert PersonalNotification.query.filter_by(user_id=person.id, dedupe_key=f"sub-paid:{payment.id}").count() == 1
    # the same month can't be paid twice; the platform pages show the person
    res = pay(client, person)
    assert res.status_code == 422 and b"already paid" in res.data
    page = client.get(f"/altar/subscriptions?month={NEXT}").data
    assert b"Amina K" in page and b"Personal" in page and b"Amount (USD)" in page and b"<b>5.00</b>" in page
    assert client.get(f"/altar/subscriptions?business=p{person.id}").status_code == 200
    assert b"Paid until" in client.get("/altar/personal").data
    # removing it (entered by mistake)
    client.post(f"/altar/subscriptions/personal/{payment.id}/delete")
    assert PersonalSubscriptionPayment.query.count() == 0


def test_unpaid_month_switches_the_account_off_and_paying_switches_it_back_on(app, client, person):
    people = []
    check_subscriptions(first_day(NEXT), personal_out=people)       # the 1st of next month, not paid
    db.session.commit()
    user = db.session.get(PersonalUser, person.id)
    assert [p.id for p in people] == [person.id] and user.switched_off and user.off_reason == "unpaid"
    assert PersonalNotification.query.filter_by(user_id=person.id, dedupe_key=f"sub-off:{NEXT}").count() == 1
    assert PlatformNotification.query.filter_by(kind="off").count() == 1
    check_subscriptions(first_day(NEXT))                             # running again changes nothing
    assert PlatformNotification.query.count() == 1

    # the right password isn't enough while switched off
    res = client.post("/private/login", data={"email": EMAIL, "password": PASSWORD})
    assert res.status_code == 422 and b"subscription isn" in res.data

    _, switched_on = record_personal_payment("Test", user, start_month=NEXT, months=1, amount=500,
                                             paid_on=first_day(NEXT), method="Cash", today=first_day(NEXT))
    db.session.commit()
    assert switched_on and not db.session.get(PersonalUser, person.id).switched_off


def test_reminder_from_the_25th(app, person):
    check_subscriptions(first_day(THIS).replace(day=24))
    assert PersonalNotification.query.filter_by(user_id=person.id, dedupe_key=f"sub-due:{NEXT}").count() == 0
    check_subscriptions(first_day(THIS).replace(day=25))
    db.session.commit()
    assert PersonalNotification.query.filter_by(user_id=person.id, dedupe_key=f"sub-due:{NEXT}").count() == 1
    assert any(m["to"] == EMAIL and "is due" in m["subject"] for m in app.extensions["mail_outbox"])


def test_a_switched_off_person_is_signed_out(client, person, signed_in):  # noqa: F811
    assert client.get(signed_in("/private/dashboard")).status_code == 200
    user = db.session.get(PersonalUser, person.id)
    user.subscription_off, user.off_reason = True, "manual"
    db.session.commit()
    g.pop("_login_user", None)          # (tests share one app context: forget the user cached by the last request)
    res = client.get(signed_in("/private/dashboard"))
    assert res.status_code == 302 and "/private/login" in res.headers["Location"]


def test_platform_switches_a_person_off_and_on(client, person):
    platform_sign_in(client)
    client.post(f"/altar/personal/{person.id}/active")
    user = db.session.get(PersonalUser, person.id)
    assert user.switched_off and user.off_reason == "manual"
    client.post(f"/altar/personal/{person.id}/active")
    assert not db.session.get(PersonalUser, person.id).switched_off


def test_settings_shows_the_subscription(client, person, signed_in):  # noqa: F811
    page = client.get(signed_in("/private/settings")).data
    assert b"Billing" in page and b"5 USD a month" in page and b"First month" in page


def test_a_business_username_cannot_look_like_a_personal_account():
    from app.models import Business

    assert Business.username_problem("p12") and Business.username_problem("plaza") is None


def test_payments_can_have_cents(client, person):
    platform_sign_in(client)
    assert pay(client, person, amount="7.50").status_code == 302
    payment = PersonalSubscriptionPayment.query.one()
    assert payment.amount == 750 and db.session.get(PersonalUser, person.id).monthly_fee == 750
    assert b"7.50" in client.get(f"/altar/subscriptions?business=p{person.id}").data
    res = pay(client, person, amount="7.505", start_month=add_months(NEXT, 1))
    assert res.status_code == 422 and b"at most 2 decimals" in res.data


def test_platform_edits_a_personal_account(client, person):
    platform_sign_in(client)
    page = client.get("/altar/personal").get_data(as_text=True)
    assert 'id="editPersonModal"' in page and f"/altar/personal/{person.id}/edit" in page        # one button: edit or delete
    data = {"name": "Amina Kayitesi", "email": "AMINA.NEW@example.com", "username": "amina.kayitesi", "currency": "USD"}
    res = client.post(f"/altar/personal/{person.id}/edit", data=data)
    assert res.status_code == 302
    user = db.session.get(PersonalUser, person.id)
    assert (user.name, user.email, user.username, user.setting.base_currency) == (
        "Amina Kayitesi", "amina.new@example.com", "amina.kayitesi", "USD")
    # mistakes open the pop-up again, nothing saved
    other = PersonalUser(name="Jean Habimana", email="jean@example.com", username="jean.habimana")
    other.set_password("x" * 12)
    db.session.add(other)
    db.session.commit()
    for bad in ({"email": "jean@example.com"}, {"username": "jean.habimana"}, {"username": "amina2"}, {"name": " "}):
        res = client.post(f"/altar/personal/{person.id}/edit", data={**data, **bad})
        assert res.status_code == 422 and b'id="e_error"' in res.data
    assert db.session.get(PersonalUser, person.id).email == "amina.new@example.com"


def test_deleting_a_personal_account_keeps_its_payments(app, client, person):
    from app.models import PersonalTransaction

    platform_sign_in(client)
    pay(client, person)
    assert PersonalSubscriptionPayment.query.count() == 1
    username = db.session.get(PersonalUser, person.id).username
    client.post(f"/altar/personal/{person.id}/delete", data={"confirm": "wrong.name"})            # must type the username
    assert db.session.get(PersonalUser, person.id) is not None
    res = client.post(f"/altar/personal/{person.id}/delete", data={"confirm": username.upper()})
    assert res.status_code == 302
    db.session.expire_all()
    assert db.session.get(PersonalUser, person.id) is None
    assert PersonalTransaction.query.filter_by(user_id=person.id).count() == 0
    payment = PersonalSubscriptionPayment.query.one()                                       # kept, with who it was
    assert payment.personal_user_id is None and payment.person_name == "Amina K" and payment.person_email == EMAIL
    page = client.get("/altar/subscriptions?month=" + NEXT).get_data(as_text=True)
    assert "Amina K" in page and "Deleted" in page
    client.post(f"/altar/subscriptions/personal/{payment.id}/delete")                            # and deleted on its own
    assert PersonalSubscriptionPayment.query.count() == 0
