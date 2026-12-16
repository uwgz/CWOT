"""Step 14: subscriptions entered by hand on the platform, automatic switch-off, reminders, platform notifications."""
from datetime import date, datetime, timezone

from app.extensions import db
from app.models import Business, Notification, PlatformAdmin, PlatformNotification, SubscriptionPayment, User
from app.models.subscription import add_months, month_key
from app.routes.platform.subscriptions import check_subscriptions, record_payment, status
from tests.test_platform import platform_sign_in

THIS = month_key(date.today())
NEXT = add_months(THIS, 1)


def first_day(key):
    return date(int(key[:4]), int(key[5:]), 1)


def shop(make_user, email="jody@example.com", started=None):
    """A business with its administrator; started = when it was created (its free month)."""
    admin = make_user()
    admin.email = email
    business = admin.business
    if started:
        business.created_at = datetime(started.year, started.month, started.day, tzinfo=timezone.utc)
    db.session.commit()
    return business, admin


def pay(client, shop_business, **overrides):
    """overrides can replace any field, the business too (business="" = none picked)."""
    data = {"business": shop_business.username, "months": "1", "start_month": NEXT, "amount": "25",
            "paid_on": date.today().isoformat(), "method": "Cash", "note": "", "back": "subscriptions"}
    data.update(overrides)
    return client.post("/altar/subscriptions/pay", data=data)


def test_new_business_gets_its_first_month_free(make_user):
    business, _ = shop(make_user)
    st = status(business)
    assert st["covers_this"] and not st["covers_next"] and st["state"] == "due"
    assert st["months"][THIS] == "free"


def test_record_payment_and_receipt(app, client, make_user):
    business, admin = shop(make_user)
    platform_sign_in(client)
    res = pay(client, business)
    assert res.status_code == 302
    p = SubscriptionPayment.query.one()
    assert p.start_month == NEXT and p.amount == 2500 and p.recorded_by_id == PlatformAdmin.query.one().id
    business = db.session.get(Business, business.id)
    assert business.monthly_fee == 2500 and status(business)["state"] == "paid"            # cents: 25.00 USD
    note = Notification.query.filter_by(user_id=admin.id, kind="subscription").one()
    assert note.title.startswith("Payment received")
    mail = app.extensions["mail_outbox"][-1]
    assert mail["to"] == "jody@example.com" and "receipt" in mail["text"].lower() and "25.00 USD" in mail["text"]


def test_cannot_pay_twice_for_a_month_or_for_the_free_month(client, make_user):
    business, _ = shop(make_user)
    platform_sign_in(client)
    pay(client, business)
    res = pay(client, business)
    assert res.status_code == 422 and b"already paid" in res.data
    res = pay(client, business, start_month=THIS)
    assert res.status_code == 422 and b"free" in res.data
    res = pay(client, business, business="")
    assert res.status_code == 422 and b"Select who paid" in res.data
    assert SubscriptionPayment.query.count() == 1


def test_yearly_payment_covers_twelve_months(make_user):
    business, _ = shop(make_user)
    record_payment("Test", business, start_month=NEXT, months=12, amount=240000, paid_on=date.today(), method="Bank transfer")
    db.session.commit()
    st = status(business)
    assert st["paid_until"] == add_months(NEXT, 11) and st["first_unpaid"] == add_months(NEXT, 12)
    assert business.monthly_fee == 20000


def test_an_unpaid_month_works_until_the_5th(make_user):
    business, admin = shop(make_user)
    assert check_subscriptions(first_day(NEXT)) == []           # the 1st: told, still working
    db.session.commit()
    assert db.session.get(Business, business.id).is_active
    assert Notification.query.filter_by(user_id=admin.id, key=f"sub-late:{NEXT}").count() == 1
    assert check_subscriptions(first_day(NEXT).replace(day=4)) == []
    assert [b.id for b in check_subscriptions(first_day(NEXT).replace(day=5))] == [business.id]


def test_unpaid_month_switches_the_business_off_and_paying_switches_it_back_on(app, client, make_user):
    business, admin = shop(make_user)
    later = first_day(NEXT).replace(day=5)                      # the 5th of next month, not paid
    off = check_subscriptions(later)
    db.session.commit()
    assert [b.id for b in off] == [business.id]
    business = db.session.get(Business, business.id)
    assert not business.is_active and business.off_reason == "unpaid"
    assert Notification.query.filter_by(user_id=admin.id, key=f"sub-off:{NEXT}").count() == 1
    assert PlatformNotification.query.filter_by(kind="off").count() == 1
    check_subscriptions(later)                                  # running again changes nothing
    assert PlatformNotification.query.count() == 1

    res = client.post("/firm/login", data={"business": business.username})
    assert b"subscription isn" in res.data                     # "… isn't paid" on the sign-in page

    _, switched_on = record_payment("Test", business, start_month=NEXT, months=1, amount=20000, paid_on=later,
                                    method="Cash", today=later)
    db.session.commit()
    assert switched_on and db.session.get(Business, business.id).is_active


def test_reminder_from_the_25th(make_user):
    business, admin = shop(make_user)
    other = Business.create("Paid Shop")
    db.session.flush()
    record_payment("Test", other, start_month=NEXT, months=1, amount=20000, paid_on=date.today(), method="Cash")
    db.session.commit()
    check_subscriptions(first_day(THIS).replace(day=24))
    assert Notification.query.filter_by(kind="subscription").count() == 0
    check_subscriptions(first_day(THIS).replace(day=25))
    db.session.commit()
    assert Notification.query.filter_by(user_id=admin.id, key=f"sub-due:{NEXT}").count() == 1
    assert [n.title for n in PlatformNotification.query.all()] == [f"{business.name} hasn't paid for "
                                                                   f"{first_day(NEXT):%B %Y}"]   # the paid shop isn't reminded


def test_manual_switch_on_needs_this_month_paid(client, make_user):
    business, _ = shop(make_user, started=date(2025, 1, 10))   # its free month was long ago
    business.is_active, business.off_reason = False, "unpaid"
    db.session.commit()
    platform_sign_in(client)
    client.post(f"/altar/businesses/{business.username}/active")
    assert not db.session.get(Business, business.id).is_active
    pay(client, business, start_month=THIS)
    assert db.session.get(Business, business.id).is_active       # paying switched it back on


def test_manual_switch_off_is_not_undone_by_paying(client, make_user):
    business, _ = shop(make_user)
    platform_sign_in(client)
    client.post(f"/altar/businesses/{business.id}/active")
    assert db.session.get(Business, business.id).off_reason == "manual"
    pay(client, business)
    assert not db.session.get(Business, business.id).is_active


def test_remove_payment(client, make_user):
    business, _ = shop(make_user)
    platform_sign_in(client)
    pay(client, business)
    p = SubscriptionPayment.query.one()
    client.post(f"/altar/subscriptions/{p.id}/delete")
    assert SubscriptionPayment.query.count() == 0


def test_platform_pages_and_notifications(client, make_user):
    business, _ = shop(make_user)
    platform_sign_in(client)
    pay(client, business)
    page = client.get("/altar/").data
    assert b"Paid until" in page and business.name.encode() in page and b"Record payment" in page
    page = client.get(f"/altar/subscriptions?month={NEXT}").data
    assert b"Who paid for" in page and b"25.00" in page
    assert client.get(f"/altar/subscriptions?business={business.username}").status_code == 200
    assert client.get("/altar/subscriptions?business=nosuchshop").status_code == 404

    check_subscriptions(first_day(add_months(NEXT, 1)).replace(day=5))   # the month after the paid one isn't paid
    db.session.commit()
    note = PlatformNotification.query.one()
    page = client.get("/altar/notifications").data
    assert note.title.encode() in page
    res = client.get(f"/altar/notifications/{note.id}")
    assert res.status_code == 302 and db.session.get(PlatformNotification, note.id).read_at is not None
    client.post(f"/altar/notifications/{note.id}/delete")
    assert db.session.get(PlatformNotification, note.id).deleted_at is not None


def test_platform_admin_is_emailed_when_a_business_is_switched_off(app, make_user):
    platform = PlatformAdmin.ensure("owner@example.com", "Secret123!")
    shop(make_user)
    check_subscriptions(first_day(NEXT).replace(day=5))
    db.session.commit()
    assert any(m["to"] == platform.email and "switched off" in m["subject"] for m in app.extensions["mail_outbox"])
    assert User.query.count() == 1


def test_every_payment_says_who_recorded_it(client, make_user):
    from app.routes.platform.subscriptions import SubscriptionError
    import pytest

    business, _ = shop(make_user)
    with pytest.raises(SubscriptionError):
        record_payment(None, business, start_month=NEXT, months=1, amount=20000, paid_on=date.today(), method="Cash")
    platform_sign_in(client)
    pay(client, business)
    payment = SubscriptionPayment.query.one()
    assert payment.recorded_by_name and payment.recorded_by_label == payment.recorded_by_name
    assert payment.recorded_by_name.encode() in client.get("/altar/subscriptions").data
