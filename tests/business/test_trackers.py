"""Trackers in a business's Reports: the same hand-entered table as Countwell Personal's (+/− amounts, column totals)."""
from app.extensions import db
from app.models import BusinessTracker, Role

URL = "/kigaliretail/reports/"
TABLE = {"columns": [{"id": "c1", "title": "January 2026"}, {"id": "c2", "title": "February 2026"}],
         "rows": [{"id": "r1", "label": "Kigali branch", "cells": {"c1": 500000, "c2": 500000}},
                  {"id": "r2", "label": "Huye branch", "cells": {"c1": -200000, "c2": 800000}}],
         "sort": {"by": "total", "first": "plus"}}


def make(client, title="Branches 2026"):
    res = client.post(URL + "trackers/new", data={"title": title})
    assert res.status_code == 302
    tracker = BusinessTracker.query.filter_by(title=title).one()
    assert res.headers["Location"].endswith(f"/kigaliretail/reports/trackers/{tracker.code}")
    return tracker


def test_a_manager_keeps_a_tracker_in_reports(client, make_user, sign_in):
    make_user()
    sign_in()
    tracker = make(client)
    assert len(tracker.code) == 10 and tracker.data["columns"][0]["title"].split()[-1].isdigit()
    page = client.get(URL + f"trackers/{tracker.code}")
    assert page.status_code == 200 and b"Branches 2026" in page.data and b"js/tracker.js" in page.data
    res = client.post(URL + f"trackers/{tracker.code}/save", json={"data": TABLE, "title": "Branches"})
    assert res.status_code == 200 and res.get_json()["ok"]
    tracker = db.session.get(BusinessTracker, tracker.id)
    assert tracker.title == "Branches" and tracker.column_total("c1") == 300000 and tracker.column_total("c2") == 1300000
    reports = client.get(URL + "trackers/").get_data(as_text=True)                       # the Trackers tab
    assert 'id="trackers"' in reports and "Branches" in reports and "+13,000" in reports      # February's total
    bad = {"columns": [{"id": "c1"}], "rows": [{"id": "r1", "cells": {"c1": "lots"}}]}
    assert client.post(URL + f"trackers/{tracker.code}/save", json={"data": bad}).status_code == 422
    assert db.session.get(BusinessTracker, tracker.id).column_total("c1") == 300000           # unchanged


def test_other_businesses_and_staff_cannot_open_it(client, make_user, sign_in):
    make_user()
    make_user(username="sam", role=Role.STAFF)
    make_user(business="Huye Shop", username="eric")
    sign_in()
    tracker = make(client)
    client.post("/firm/logout")
    sign_in(business="Huye Shop", username="eric")
    assert client.get(f"/huyeshop/reports/trackers/{tracker.code}").status_code == 404
    assert client.post(f"/huyeshop/reports/trackers/{tracker.code}/save", json={"data": TABLE}).status_code == 404
    client.post("/firm/logout")
    sign_in(username="sam")
    assert client.get(URL + f"trackers/{tracker.code}").status_code in (302, 403)


def test_deleting_a_business_tracker(client, make_user, sign_in):
    make_user()
    sign_in()
    tracker = make(client)
    assert client.post(URL + f"trackers/{tracker.code}/delete").status_code == 302
    assert BusinessTracker.query.count() == 0


def test_a_new_tracker_is_named_in_a_pop_up(client, make_user, sign_in):
    make_user()
    sign_in()
    page = client.get("/kigaliretail/reports/trackers/").get_data(as_text=True)
    shown, popup = page.split('id="trackerModal"', 1)
    assert 'data-open-modal="trackerModal"' in shown and 'name="title"' not in shown     # a button, no box on the page
    assert 'name="title"' in popup and "New tracker" in popup
