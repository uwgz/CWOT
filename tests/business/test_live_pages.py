"""Open pages say "Something changed" only when someone changed something: never for what the app sets up by itself
(the suggested work reports, the stock's first location), on a page visit or in the background."""
from datetime import datetime, timezone

from flask import g

from app.extensions import db
from app.models import Product
from app.utils.live import stamp
from tests.business.test_returns import sell
from tests.business.test_stock import purchase


def _pages(app):
    return sorted(r.rule.replace("<biz:biz>", "kigaliretail") for r in app.url_map.iter_rules()
                  if "GET" in r.methods and r.rule.startswith("/<biz:biz>/") and "<" not in r.rule[11:])


def test_opening_pages_changes_nothing(app, client, make_user, sign_in):
    business_id = make_user().business_id
    sign_in()
    moved = []
    for _ in range(2):                                   # (the first visit sets things up)
        for page in _pages(app):
            before = stamp(business_id)
            g.pop("_login_user", None)
            client.get(page)
            db.session.expire_all()
            if stamp(business_id) != before:
                moved.append(page)
    assert moved == []


def test_the_background_reminders_change_nothing_but_a_sale_does(app, client, make_user, sign_in):
    from app.routes.business.workreports.services import send_reminders

    business_id = make_user().business_id
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(name="Rice", quantity="10", unit_cost="400"))
    before = stamp(business_id)
    send_reminders(datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc))   # sets up the suggested reports
    db.session.commit()
    assert stamp(business_id) == before
    sell(client, Product.query.first(), qty=2, price=600)
    db.session.expire_all()
    assert stamp(business_id) != before                                  # a real change still says so
