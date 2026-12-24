"""Trackers on the Goals page: items × periods with + and − amounts, and the total of every column."""
from app.extensions import db
from app.models import PersonalTracker, PersonalUser
from tests.personal.test_pages import PASSWORD, person, signed_in  # noqa: F401  (fixtures)


def make(client, signed_in, title="My businesses 2026", currency="RWF"):  # noqa: F811
    res = client.post(signed_in("/private/goals/trackers/new"), data={"title": title, "currency": currency})
    assert res.status_code == 302
    tracker = PersonalTracker.query.filter_by(title=title).one()
    assert res.headers["Location"].endswith(f"/amina.k/goals/trackers/{tracker.code}")
    return tracker


TABLE = {"columns": [{"id": "c1", "title": "January 2026"}, {"id": "c2", "title": "February 2026"}],
         "rows": [{"id": "r1", "label": "Business 1", "cells": {"c1": 500000, "c2": 500000}},
                  {"id": "r2", "label": "Business 2", "cells": {"c1": -200000, "c2": 800000}}],
         "sort": {"by": "c1", "first": "minus"}}


def test_a_tracker_adds_up_each_column(client, signed_in, person):  # noqa: F811
    tracker = make(client, signed_in)
    assert len(tracker.code) == 10 and tracker.columns[0]["title"].split()[-1].isdigit()    # starts with this month
    page = client.get(signed_in(f"/private/goals/trackers/{tracker.code}"))
    assert page.status_code == 200 and b"My businesses 2026" in page.data
    res = client.post(signed_in(f"/private/goals/trackers/{tracker.code}/save"), json={"data": TABLE, "title": "Shops"})
    assert res.status_code == 200 and res.get_json()["ok"]
    tracker = db.session.get(PersonalTracker, tracker.id)
    assert tracker.title == "Shops" and tracker.column_total("c1") == 300000 and tracker.column_total("c2") == 1300000
    assert tracker.data["sort"] == {"by": "c1", "first": "minus"}
    goals = client.get(signed_in("/private/goals/trackers")).get_data(as_text=True)
    assert "Shops" in goals and "February 2026" in goals and "13,000" in goals             # the last column's total


def test_what_is_saved_is_checked(client, signed_in, person):  # noqa: F811
    tracker = make(client, signed_in)
    url = signed_in(f"/private/goals/trackers/{tracker.code}/save")
    odd = {"columns": [{"id": "c1", "title": "Jan"}, {"id": "c1", "title": "Again"}, {"id": "BAD ID!", "title": "x"}],
           "rows": [{"id": "r1", "label": "  A   shop ", "cells": {"c1": 100, "nope": 5, "c2": 0}}],
           "sort": {"by": "missing", "first": "sideways"}}
    assert client.post(url, json={"data": odd}).status_code == 200
    data = db.session.get(PersonalTracker, tracker.id).data
    assert [c["id"] for c in data["columns"]] == ["c1", "c2", "c3"]                          # ids made unique
    assert data["rows"][0] == {"id": "r1", "key": 1, "label": "A shop", "cells": {"c1": 100}}
    assert data["sort"] == {"by": "", "first": ""}
    res = client.post(url, json={"data": {"columns": [{"id": "c1"}], "rows": [{"id": "r1", "cells": {"c1": "lots"}}]}})
    assert res.status_code == 422 and not res.get_json()["ok"]
    many = {"columns": [{"id": "c1"}], "rows": [{"id": f"r{n}", "label": "x"} for n in range(301)]}
    assert client.post(url, json={"data": many}).status_code == 422


def test_only_your_own_trackers(client, signed_in, person):  # noqa: F811
    other = PersonalUser(name="Jean Bosco", email="jean@example.com")
    other.set_password(PASSWORD)
    db.session.add(other)
    db.session.commit()
    theirs = PersonalTracker(user_id=other.id, code="abcdefghjk", title="Theirs", currency="RWF", data=TABLE)
    db.session.add(theirs)
    db.session.commit()
    assert client.get(signed_in("/private/goals/trackers/abcdefghjk")).status_code == 404
    assert client.post(signed_in("/private/goals/trackers/abcdefghjk/save"), json={"data": TABLE}).status_code == 404
    assert client.post(signed_in("/private/goals/trackers/abcdefghjk/delete")).status_code == 404
    assert db.session.get(PersonalTracker, theirs.id).data == TABLE


def test_deleting_a_tracker(client, signed_in, person):  # noqa: F811
    tracker = make(client, signed_in)
    res = client.post(signed_in(f"/private/goals/trackers/{tracker.code}/delete"))
    assert res.status_code == 302 and PersonalTracker.query.count() == 0


def test_letters_numbers_widths_and_explanations(client, signed_in, person):  # noqa: F811
    tracker = make(client, signed_in)
    url = signed_in(f"/private/goals/trackers/{tracker.code}/save")
    table = {"columns": [{"id": "c1", "title": "What I need (actual price)", "width": 260, "note": "Full price, quotes of May"},
                         {"id": "c2", "title": "Already have"}],
             "rows": [{"id": "r1", "label": "Photography", "cells": {"c1": 850000}, "note": "Photographer, album\ndrone video"},
                      {"id": "r2", "label": "Gaming"}],
             "item_width": 5000}
    client.post(url, json={"data": table})
    data = db.session.get(PersonalTracker, tracker.id).data
    assert [c["key"] for c in data["columns"]] == ["A", "B"] and [r["key"] for r in data["rows"]] == [1, 2]
    assert data["columns"][0]["width"] == 260 and data["item_width"] == 800                  # kept within 70–800
    assert data["rows"][0]["note"] == "Photographer, album\ndrone video" and data["columns"][0]["note"].startswith("Full")
    # remove column A and item 1, add one of each: the letters and numbers are never given again
    data["columns"] = data["columns"][1:] + [{"id": "c3", "title": "New"}]
    data["rows"] = data["rows"][1:] + [{"id": "r3", "label": "New"}]
    client.post(url, json={"data": data})
    data = db.session.get(PersonalTracker, tracker.id).data
    assert [c["key"] for c in data["columns"]] == ["B", "C"] and [r["key"] for r in data["rows"]] == [2, 3]
    assert data["seq"] == {"col": 3, "row": 3}


def test_goal_has_three_tabs_and_the_calculator(client, signed_in, person):  # noqa: F811
    """Goal: Goals, Trackers and Goal calculator tabs. The calculator is worked out in the browser: nothing saved."""
    goals = client.get(signed_in("/private/goals")).get_data(as_text=True)
    assert "Goals</a>" in goals and "Trackers</a>" in goals and "Goal calculator</a>" in goals
    assert "New tracker" not in goals                                                   # trackers have their own tab
    assert "New tracker" in client.get(signed_in("/private/goals/trackers")).get_data(as_text=True)
    calc = client.get(signed_in("/private/goals/calculator")).get_data(as_text=True)
    assert 'id="calc-page"' in calc and "Instant manual goal calculator" in calc and 'data-calc="goal"' in calc
    assert "<dialog" not in calc[calc.index('id="calc-page"'):calc.index('id="calc-page"') + 2000]


def test_a_tracker_card_shows_its_latest_columns_as_bars():
    """The list's cards: the latest columns' totals as small bars (a minus hangs below), and the last change."""
    from app.utils.tracker_table import card

    data = {"columns": [{"id": "c1", "key": "A", "title": "Jan"}, {"id": "c2", "key": "B", "title": "Feb"},
                        {"id": "c3", "key": "C", "title": "Mar"}],
            "rows": [{"id": "r1", "key": 1, "label": "Shop", "cells": {"c1": 40000, "c2": -10000, "c3": 20000}}]}
    got = card("abc", "Shops", data)
    assert got["bars"] == [{"title": "Jan", "h": 100, "minus": False}, {"title": "Feb", "h": 25, "minus": True},
                           {"title": "Mar", "h": 50, "minus": False}]
    assert got["change"] == 300 and got["change_text"] == "+300" and got["last_total_text"] == "+200"
    empty = card("abd", "New", {"columns": [], "rows": []})
    assert empty["bars"] == [] and empty["change"] is None
