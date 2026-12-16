"""Live pages (app/utils/live.py): a saved change moves the business's stamp; open pages ask for it and load again."""
import time

from app.models import Partner

B = "/kigaliretail"


def stamp_now(client):
    res = client.get(B + "/notifications/changed")
    assert res.status_code == 200 and res.headers["Cache-Control"] == "no-store"
    return res.get_json()["v"]


def test_a_saved_change_moves_the_stamp_and_reading_does_not(client, make_user, sign_in):
    make_user()
    sign_in()
    page = client.get(B + "/partners/").get_data(as_text=True)
    assert 'data-live-url="/kigaliretail/notifications/changed"' in page
    before = stamp_now(client)
    client.get(B + "/partners/")                                   # only looking: nothing changed
    assert stamp_now(client) == before
    time.sleep(0.01)
    client.post(B + "/partners/save", data={"name": "One Transport LTD", "kind": "Customer", "note": "Orders on Mondays",
                                            "back": "partners"})
    assert Partner.query.count() == 1
    after = stamp_now(client)
    assert after > before
    assert f'data-live-v="{after}"' in client.get(B + "/partners/").get_data(as_text=True)   # the page knows it


def test_asking_is_not_activity(client, make_user, sign_in):
    make_user()
    sign_in()
    with client.session_transaction() as s:
        s["last"] = last = time.time() - 120
    client.get(B + "/notifications/changed")
    with client.session_transaction() as s:
        assert s["last"] == last                                    # the idle clock keeps running



def test_the_windows_app_being_used_is_not_a_change(client, make_user):
    """Working in the Windows app notes its sign-in's "last used" once a minute: that alone must not move the stamp,
    or the person's own app says "Something changed" while nobody else did anything."""
    from datetime import timedelta

    from app.extensions import db
    from app.models import ApiToken
    from app.models.mixins import as_utc, utcnow
    from app.routes.api import tokens
    from app.utils.live import stamp
    from tests.test_api import api_sign_in, get

    user = make_user()
    token = api_sign_in(client)
    row = ApiToken.query.filter_by(user_id=user.id).first()
    row.last_used_at = utcnow() - timedelta(seconds=tokens.TOUCH_EVERY + 5)   # a minute since: the next call notes it
    db.session.commit()
    before = stamp(user.business_id)
    time.sleep(0.01)
    assert get(client, "/me", token).status_code == 200
    db.session.refresh(row)
    assert (utcnow() - as_utc(row.last_used_at)).total_seconds() < 5           # it was noted …
    assert stamp(user.business_id) == before                                    # … and nothing "changed"
