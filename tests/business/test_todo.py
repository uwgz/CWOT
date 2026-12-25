"""To do: managers give daily tasks to their team, administrators to anyone; everyone has private tasks of their
own; ticking keeps who and when (with a note or photo); the weekly report counts done and missed."""
from datetime import date, datetime, timedelta, timezone

from app.extensions import db
from app.models import Employee, Role, Task, TaskDone
from app.routes.business.todo import services as todo

TODO = "/kigaliretail/todo/"


def _form(**values):
    from werkzeug.datastructures import MultiDict

    days = values.pop("days", [])
    form = MultiDict(values)
    for d in days:
        form.add("days", str(d))
    return form


def _staff(make_user):
    admin = make_user()
    mia = make_user(username="mia.k", role=Role.MANAGER, name="Mia K")
    eric = make_user(username="eric.n", role=Role.STAFF, name="Eric N")
    ana = make_user(username="ana.u", role=Role.STAFF, name="Ana U")
    return admin, mia, eric, ana


def _employee(user, boss=None):
    e = Employee(business_id=user.business_id, user_id=user.id, first_name=user.full_name.split()[0],
                 last_name=user.full_name.split()[-1], job_title="Staff", manager_id=boss.id if boss else None)
    db.session.add(e)
    db.session.commit()
    return e


def test_who_may_give_tasks_to_whom(make_user, app):
    admin, mia, eric, ana = _staff(make_user)
    with app.test_request_context():
        assert {u.username for u in todo.team_of(admin)} >= {"jody.d", "mia.k", "eric.n", "ana.u"}   # administrators: anyone
        assert {u.username for u in todo.team_of(mia)} == {"mia.k", "eric.n", "ana.u"}             # nobody under her yet
        boss = _employee(mia)
        _employee(eric, boss)                                                                     # Eric reports to Mia
        _employee(ana)
        assert [u.username for u in todo.team_of(mia)] == ["mia.k", "eric.n"]                      # her Org chart team
        assert [u.username for u in todo.team_of(eric)] == ["eric.n"]                              # staff: themselves
        assert not todo.can_give(eric) and todo.can_give(mia)


def test_what_is_on_a_days_list(make_user, app):
    admin, _, eric, _ = _staff(make_user)
    monday = date(2026, 12, 21)
    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    with app.test_request_context():
        todo.save_task(admin, _form(title="Count the cash drawer", repeat="daily", user_id=eric.id), now=now)
        todo.save_task(admin, _form(title="Clean the shelves", repeat="days", days=[0, 3], user_id=eric.id), now=now)
        todo.save_task(admin, _form(title="Call the cement supplier", repeat="once", due="2026-12-23", user_id=eric.id), now=now)
        db.session.commit()
        titles = lambda d: [e["task"].title for e in todo.day_list(eric, d, now)]
        assert set(titles(monday)) == {"Count the cash drawer", "Clean the shelves"}
        assert set(titles(monday + timedelta(days=1))) == {"Count the cash drawer"}                  # Tuesday
        assert "Call the cement supplier" in titles(monday + timedelta(days=2))                      # its date
        later = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
        late = next(e for e in todo.day_list(eric, date(2026, 12, 26), later) if e["task"].repeat == "once")
        assert late["status"] == "late"                                                              # stays on, late


def test_ticking_done_and_private_tasks(make_user, app):
    admin, _, eric, _ = _staff(make_user)
    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    with app.test_request_context():
        given = todo.save_task(admin, _form(title="Count the cash drawer", repeat="daily", user_id=eric.id), now=now)
        own = todo.save_task(eric, _form(title="Buy a notebook", repeat="once", due="2026-12-21"), now=now)
        db.session.commit()
        assert own.private and own.user_id == eric.id                                    # staff: always their own
        try:
            todo.tick(admin, given, date(2026, 12, 21), now=now)
            raise AssertionError("only the person it is for may tick it")
        except todo.TaskError:
            pass
        row = todo.tick(eric, given, date(2026, 12, 21), note="All correct", now=now)
        db.session.commit()
        assert row.done_by_name == "Eric N" and row.note == "All correct"
        team = todo.team_day(admin, date(2026, 12, 21), now)
        eric_row = next(p for p in team if p["user"].id == eric.id)
        assert [e["task"].title for e in eric_row["entries"]] == ["Count the cash drawer"]   # the private one stays private
        assert eric_row["done"] == 1


def test_the_week_counts_done_and_missed(make_user, app):
    admin, _, eric, _ = _staff(make_user)
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)                    # Sunday
    with app.test_request_context():
        daily = todo.save_task(admin, _form(title="Count the cash drawer", repeat="daily", user_id=eric.id), now=now)
        todo.save_task(eric, _form(title="Private one", repeat="daily"), now=now)
        db.session.commit()
        for d in (20, 21, 22):
            db.session.add(TaskDone(business_id=daily.business_id, task_id=daily.id, day=date(2026, 12, d), done_by_name="Eric N"))
        db.session.commit()
        week = todo.week_numbers(admin.business_id, date(2026, 12, 20), date(2026, 12, 26))
        assert week == [{"name": "Eric N", "done": 3, "missed": 4}]               # 7 days, 3 ticked; private not counted


def test_the_pages_and_the_windows_app(client, make_user, sign_in):
    from tests.test_api import API, api_sign_in, auth
    from tests.test_api_pages import post

    admin, _, eric, _ = _staff(make_user)
    sign_in()
    page = client.get(TODO).get_data(as_text=True)
    assert "My tasks" in page and "Manage tasks" in page and "No tasks for this day." in page
    today = todo.today_for(admin).isoformat()
    res = client.post(TODO + "tasks", data={"title": "Count the cash drawer", "repeat": "daily", "user_id": eric.id,
                                            "due": today, "back": "todo.manage"}, follow_redirects=True)
    assert "Task added to Eric N." in res.get_data(as_text=True)
    from app.models import Message, Notification

    note = Notification.query.filter_by(user_id=eric.id, kind="task").one()          # a notification …
    assert note.title == "You have a task to complete" and "cash drawer" not in (note.body or "")
    chat = Message.query.filter_by(recipient_id=eric.id, sender_id=admin.id).one()   # … a chat message from who gave it …
    assert chat.body.startswith("You have a task to complete.\n\n↪ To do\n") and "cash drawer" not in chat.body
    mail = [m for m in client.application.extensions.get("mail_outbox", []) if m["to"] == "eric.n@example.com"]
    assert mail and "you have a task to complete" in mail[-1]["subject"] and "cash drawer" not in mail[-1]["text"]   # … and an email
    client.post(TODO + "tasks", data={"title": "Read the new price list", "repeat": "daily", "user_id": admin.id})
    assert Message.query.filter_by(recipient_id=admin.id).count() == 0           # a task for yourself: no alerts
    assert "Count the cash drawer" in client.get(TODO + "manage").get_data(as_text=True)
    assert "Eric N" in client.get(TODO + "team").get_data(as_text=True)
    client.post("/firm/logout")

    sign_in(username="eric.n")
    page = client.get(TODO).get_data(as_text=True)
    assert "Count the cash drawer" in page and "Manage tasks" not in page
    assert client.get(TODO + "team").status_code == 403
    task = Task.query.filter_by(title="Count the cash drawer").one()
    client.post(TODO + f"tasks/{task.code}/done", data={"day": today})
    assert TaskDone.query.filter_by(task_id=task.id).count() == 1

    token = api_sign_in(client, username="eric.n")
    mine = client.get(API + "/todo", headers=auth(token)).get_json()
    assert mine["entries"][0]["title"] == "Count the cash drawer" and mine["entries"][0]["status"] == "done"
    assert client.get(API + "/todo/team", headers=auth(token)).status_code == 403
    done_id = mine["entries"][0]["done"]["id"]
    assert post(client, f"/web/todo/done/{done_id}/note", token, {"note": "All correct"}).get_json()["ok"]
    assert TaskDone.query.get(done_id).note == "All correct"
    assert post(client, "/web/todo/tasks", token, {"title": "Buy a notebook", "repeat": "once", "due": today})\
        .get_json()["ok"]
    assert Task.query.filter_by(title="Buy a notebook").one().private


def test_every_todo_page_opens_with_the_menu(client, make_user, sign_in):
    _staff(make_user)
    sign_in()
    for page in ("", "team", "manage", "?day=2026-12-20", "team?day=2026-12-28"):
        res = client.get(TODO + page)
        assert res.status_code == 200, page
        assert 'id="sidebar"' in res.get_data(as_text=True)          # the main menu is there too
