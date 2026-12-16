"""Paid features (app/utils/features.py): the Desktop app and Offline work, each on its own dates from the day it was
bought; not renewed, it simply switches off that day (nothing owed). Offline work needs the Desktop app."""
from datetime import date

import pytest
from flask import g

from app.extensions import db
from app.models import Business, FeaturePayment, Notification, OfflineSession, PlatformNotification, Role
from app.utils import features
from tests.test_api import API, api_sign_in, get
from tests.test_platform import platform_sign_in

DEC6 = date(2026, 12, 6)


def shop(make_user):
    return make_user().business


def test_a_feature_runs_from_the_day_it_was_bought(make_user):
    b = shop(make_user)
    p = features.record("Test", b, "desktop", months=1, amount=500, today=DEC6)
    assert (p.starts_on, p.ends_on) == (DEC6, date(2027, 1, 6))
    assert features.has(b, "desktop", date(2027, 1, 5)) and not features.has(b, "desktop", date(2027, 1, 6))

    # renewed while it works: the new months follow on
    p = features.record("Test", b, "desktop", months=3, amount=1500, today=date(2027, 1, 3))
    assert (p.starts_on, p.ends_on) == (date(2027, 1, 6), date(2027, 4, 6))

    # paid after it switched off: from that day, nothing owed for the days it was off
    p = features.record("Test", b, "desktop", months=1, amount=500, today=date(2027, 4, 20))
    assert (p.starts_on, p.ends_on) == (date(2027, 4, 20), date(2027, 5, 20))
    assert not features.has(b, "desktop", date(2027, 4, 10))


def test_bought_on_the_31st_renews_on_the_last_day_of_shorter_months(make_user):
    b = shop(make_user)
    p = features.record("Test", b, "desktop", months=1, amount=500, today=date(2027, 1, 31))
    assert p.ends_on == date(2027, 2, 28)
    p = features.record("Test", b, "desktop", months=1, amount=500, today=date(2027, 2, 20))
    assert p.ends_on == date(2027, 3, 31)


def test_the_first_month_is_free_once(make_user):
    b = shop(make_user)
    features.record("Test", b, "desktop", months=1, free=True, today=DEC6)
    with pytest.raises(features.FeatureError):
        features.record("Test", b, "desktop", months=1, free=True, today=date(2027, 2, 1))
    with pytest.raises(features.FeatureError):
        features.record("Test", b, "desktop", months=2, amount=500, today=DEC6)      # 1, 3, 6 or 12


def test_offline_work_needs_the_desktop_app(make_user):
    b = shop(make_user)
    with pytest.raises(features.FeatureError):
        features.record("Test", b, "offline", months=1, free=True, today=DEC6)
    features.record("Test", b, "desktop", months=1, amount=500, today=DEC6)
    features.record("Test", b, "offline", months=3, amount=900, today=DEC6)
    assert features.has(b, "offline", date(2027, 1, 1))
    later = date(2027, 2, 1)                                   # the Desktop app lapsed on Jan 6
    assert not features.has(b, "offline", later)
    st = features.state(b, "offline", later)
    assert st["blocked"] and st["paid"] and not st["on"]
    features.record("Test", b, "desktop", months=1, amount=500, today=later)
    assert features.has(b, "offline", later)                  # its own paid days count again


def test_only_the_latest_payment_can_be_removed(make_user):
    b = shop(make_user)
    first = features.record("Test", b, "desktop", months=1, amount=500, today=DEC6)
    second = features.record("Test", b, "desktop", months=1, amount=500, today=DEC6)
    with pytest.raises(features.FeatureError):
        features.remove(first)
    features.remove(second)
    assert FeaturePayment.query.count() == 1


def test_reminded_three_days_before_and_told_the_day_it_switches_off(make_user):
    from app.routes.platform.subscriptions import check_subscriptions

    from datetime import datetime, timezone

    admin = make_user()
    b = admin.business
    b.created_at = datetime(2027, 1, 1, tzinfo=timezone.utc)   # January is its free month: only the feature lapses
    features.record("Test", b, "desktop", months=1, amount=500, today=DEC6)
    db.session.commit()
    check_subscriptions(date(2027, 1, 2))
    assert Notification.query.filter(Notification.key.like("feat-due:desktop:%")).count() == 0
    check_subscriptions(date(2027, 1, 3))
    db.session.commit()
    assert Notification.query.filter_by(user_id=admin.id, key="feat-due:desktop:2027-01-06").count() == 1
    check_subscriptions(date(2027, 1, 6))
    db.session.commit()
    assert Notification.query.filter_by(user_id=admin.id, key="feat-off:desktop:2027-01-06").count() == 1
    assert PlatformNotification.query.filter_by(kind="feature").count() == 1
    assert db.session.get(Business, b.id).is_active          # only the feature is off, not the business


def test_the_platform_turns_features_on_and_records_payments(client, make_user, app):
    admin = make_user()
    platform_sign_in(client)
    client.post("/altar/businesses/kigaliretail/features/desktop", data={"free": "1", "seats": "3"})
    b = db.session.get(Business, admin.business_id)
    assert b.desktop_on
    assert any(m["to"] == admin.email and "Desktop app is on" in m["subject"] for m in app.extensions["mail_outbox"])
    client.post("/altar/businesses/kigaliretail/features/desktop", data={"months": "3", "amount": "15", "method": "Cash"})
    p = FeaturePayment.query.order_by(FeaturePayment.id.desc()).first()
    assert p.months == 3 and p.amount == 1500 and p.starts_on == FeaturePayment.query.first().ends_on
    page = client.get("/altar/").get_data(as_text=True)
    assert "Desktop app" in page and "On until" in page
    assert "Feature payments" in client.get("/altar/subscriptions?business=kigaliretail").get_data(as_text=True)


def test_the_business_sees_its_features_in_settings(client, make_user, sign_in):
    admin = make_user()
    features.record("Test", admin.business, "desktop", months=1, free=True)
    db.session.commit()
    sign_in()
    page = client.get("/kigaliretail/settings/").get_data(as_text=True)
    assert "CountWell One features" in page and "On until" in page and "Offline work" in page


def test_the_desktop_app_needs_the_desktop_feature(client, make_user):
    make_user()
    token = api_sign_in(client)                                # (gives the business its free month)
    assert get(client, "/me", token).status_code == 200
    FeaturePayment.query.delete()
    db.session.commit()
    res = get(client, "/me", token)
    assert res.status_code == 401 and res.get_json()["error"] == "no_desktop"
    g.pop("_login_user", None)
    assert client.post(f"{API}/auth/business", json={"business": "kigaliretail"}).status_code == 403


def test_someone_working_offline_may_still_send_their_work_after_it_switches_off(client, make_user):
    from tests.test_api_pages import post
    from tests.test_offline_lock import offline_business

    make_user()
    token = api_sign_in(client)
    offline_business()
    res = post(client, "/offline/start", token, {})
    code = res.get_json()["code"]
    FeaturePayment.query.delete()                              # both features lapse meanwhile
    db.session.commit()
    assert get(client, "/me", token).status_code == 200        # the offline person still gets in …
    assert post(client, "/offline/finish", token, {"code": code, "sent": 0}).status_code == 200
    assert OfflineSession.query.one().status == "synced"
    assert get(client, "/me", token).status_code == 401        # … until their work is back
    assert post(client, "/offline/start", token, {}).status_code == 401


def test_the_database_brings_itself_up_to_date_once(app, client):
    from app.models import SchemaMark
    from app.utils import schema

    app.config["AUTO_SCHEMA"] = True
    schema._checked = False
    client.get("/")
    assert db.session.get(SchemaMark, f"schema:{schema.SCHEMA_VERSION}") is not None
    assert schema._checked


def test_adding_a_column_the_live_site_just_added_does_not_stop_init_db():
    """`flask init-db` and the live site's first request can bring the same database up to date at once."""
    from app.utils.schema import add_column_statement

    assert add_column_statement("personal_users", "idle_out", "FLOAT", "postgresql") == \
        'ALTER TABLE "personal_users" ADD COLUMN IF NOT EXISTS "idle_out" FLOAT'
    assert add_column_statement("users", "idle_out", "FLOAT", "sqlite") == 'ALTER TABLE "users" ADD COLUMN "idle_out" FLOAT'


def test_init_db_reads_every_table_at_once(app):
    from app.utils.schema import add_missing_columns, add_missing_indexes, columns_of_every_table

    columns = columns_of_every_table(db)
    assert "personal_users" in columns and "idle_out" in columns["personal_users"]
    assert add_missing_columns() == [] and add_missing_indexes() == []      # a database already up to date


def test_init_db_tries_a_step_again_when_the_connection_drops(app, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from app.cli import retrying_if_the_connection_drops

    # (the tests' database lives in memory: closing its connection would erase it)
    monkeypatch.setattr(db.engine, "dispose", lambda *args, **kwargs: None)
    tries = []

    def flaky_step():
        tries.append(1)
        if len(tries) == 1:
            raise OperationalError("SELECT 1", {}, Exception("server closed the connection unexpectedly"))
        return ["done"]

    assert retrying_if_the_connection_drops(flaky_step) == ["done"] and len(tries) == 2
