"""To-do rules: who may give tasks to whom, what is on a day's list, ticking done, and the week's numbers for the
weekly report. Managers give tasks to the people under them in the Org chart (everyone below manager when nobody is
under them yet); administrators to anyone. Private tasks are their owner's alone."""
import secrets
from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models import Employee, Role, Task, TaskDone, User
from app.models.business.task import REPEATS
from app.utils.tenant import for_business
from app.utils.timezones import local_now

TITLE_MAX, DETAILS_MAX, NOTE_MAX = 120, 1000, 500


class TaskError(ValueError):
    pass


def today_for(user, now=None):
    return local_now(user, now).date()


def can_give(user):
    return user.has_role(Role.MANAGER)


def team_of(user):
    """The accounts this person may give tasks to (themselves included), by name."""
    people = [u for u in for_business(User, user.business_id).filter(User.is_active_account.is_(True))
              if not u.is_auditor]
    if user.has_role(Role.ADMIN):
        return sorted(people, key=lambda u: u.full_name.lower())
    if not user.has_role(Role.MANAGER):
        return [user]
    staff = {e.id: e for e in for_business(Employee, user.business_id).filter(Employee.status == "active")}
    mine = next((e for e in staff.values() if e.user_id == user.id), None)
    under, todo = set(), [mine.id] if mine else []
    while todo:                                           # everyone below them in the Org chart
        boss = todo.pop()
        for e in staff.values():
            if e.manager_id == boss and e.id not in under:
                under.add(e.id)
                todo.append(e.id)
    ids = {staff[i].user_id for i in under if staff[i].user_id}
    if not ids:                                           # nobody under them yet: everyone below manager
        ids = {u.id for u in people if not u.has_role(Role.MANAGER)}
    ids.add(user.id)
    return sorted((u for u in people if u.id in ids), key=lambda u: (u.id != user.id, u.full_name.lower()))


def _check(form):
    title = " ".join((form.get("title") or "").split())
    details = (form.get("details") or "").strip()
    repeat = form.get("repeat") or "once"
    if not title:
        raise TaskError("Give the task a name, e.g. Count the cash drawer.")
    if len(title) > TITLE_MAX or len(details) > DETAILS_MAX:
        raise TaskError(f"Keep the name under {TITLE_MAX} characters and the details under {DETAILS_MAX}.")
    if repeat not in REPEATS:
        raise TaskError("Pick how often: once, every day, or on chosen days.")
    days = sorted({int(d) for d in (form.getlist("days") if hasattr(form, "getlist") else form.get("days") or [])
                   if str(d).isdigit() and 0 <= int(d) <= 6})
    if repeat == "days" and not days:
        raise TaskError("Pick at least one day of the week.")
    due = None
    if repeat == "once":
        try:
            due = datetime.strptime(form.get("due") or "", "%Y-%m-%d").date()
        except ValueError:
            raise TaskError("Pick the day it is for.") from None
    return title, details or None, repeat, ",".join(map(str, days)) if repeat == "days" else "", due


def save_task(viewer, form, task=None, now=None):
    """A new task (or changes to one). Given to someone in their team, or their own private one."""
    title, details, repeat, days, due = _check(form)
    today = today_for(viewer, now)
    private = bool(form.get("private")) and task is None
    if task is None:
        if private or not can_give(viewer):
            owner = viewer
            private = True
        else:
            wanted = form.get("user_id")
            owner = next((u for u in team_of(viewer) if str(u.id) == str(wanted)), None)
            if owner is None:
                raise TaskError("Pick who does it, from your team.")
        if repeat == "once" and due < today:
            raise TaskError("Pick today or a day after it.")
        task = Task(business_id=viewer.business_id, code=secrets.token_hex(8), user_id=owner.id, private=private,
                    given_by_id=viewer.id, given_by_name=viewer.full_name, starts=min(today, due or today))
        db.session.add(task)
    task.title, task.details, task.repeat, task.days, task.due = title, details, repeat, days, due
    return task


def assigned_alert(task, by):
    """A task given to someone else: an email, a notification and a chat message from who gave it."""
    from flask import request, url_for

    from app.routes.business.messages.routes import REF_MARK
    from app.routes.business.messages.services import send
    from app.routes.business.notifications.services import notify
    from config import BUSINESS_PREFIX

    person = task.user
    if task.private or person is None or person.id == by.id:
        return
    day = (task.due or task.starts).isoformat()
    title = "You have a task to complete"
    notify(task.business_id, [person], kind="task", key=f"task:{task.id}", title=title, body=f"From {by.full_name}",
           link=f"{BUSINESS_PREFIX}/todo/?day={day}",
           email={"subject": title.lower(), "tone": "info",
                  "intro": f"Hi {person.first_name}, you have a task to complete. Open To do to see it.",
                  "button": ("Open To do", f"{BUSINESS_PREFIX}/todo/?day={day}")})
    link = request.host_url.rstrip("/") + url_for("todo.index", day=day)
    send(by, person.id, f"You have a task to complete.\n\n{REF_MARK} To do\n{link}")


def may_change(viewer, task):
    """The owner of a private task; otherwise who gave it, or an administrator."""
    if task.private:
        return task.user_id == viewer.id
    return task.given_by_id == viewer.id or viewer.has_role(Role.ADMIN)


def done_map(tasks, first, last):
    """{(task id, day): TaskDone} for these tasks between two days, plus one-time tasks' ticks on any day."""
    ids = [t.id for t in tasks]
    if not ids:
        return {}, {}
    rows = TaskDone.query.filter(TaskDone.task_id.in_(ids)).all()
    by_day = {(r.task_id, r.day): r for r in rows if first <= r.day <= last}
    once = {r.task_id: r for r in rows if r.task.repeat == "once"}
    return by_day, once


def _entry(task, day, today, by_day, once):
    if task.repeat == "once":
        tick = once.get(task.id)
        if tick and tick.day != day:
            return None                                    # done on another day: on that day's list only
    else:
        tick = by_day.get((task.id, day))
    if not tick and not task.due_on(day):
        return None
    late = task.repeat == "once" and task.due is not None and (tick.day if tick else min(day, today)) > task.due
    status = "done" if tick else ("late" if late or day < today else "todo")
    return {"task": task, "tick": tick, "status": status, "late": late}


def day_list(user, day, now=None, include_private=True):
    """This person's tasks for a day: what to do, what's done (by whom, when), what is late."""
    today = today_for(user, now)
    q = Task.query.filter(Task.business_id == user.business_id, Task.user_id == user.id, Task.starts <= day)
    if not include_private:
        q = q.filter(Task.private.is_(False))
    tasks = q.order_by(Task.created_at).all()
    by_day, once = done_map(tasks, day, day)
    out = [e for e in (_entry(t, day, today, by_day, once) for t in tasks) if e]
    order = {"late": 0, "todo": 1, "done": 2}
    return sorted(out, key=lambda e: (order[e["status"]], e["task"].private, e["task"].title.lower()))


def team_day(viewer, day, now=None):
    """Each person in the viewer's team (themselves left out): their given tasks for a day. Private ones stay private."""
    out = []
    for person in team_of(viewer):
        if person.id == viewer.id:
            continue
        entries = day_list(person, day, now, include_private=False)
        out.append({"user": person, "entries": entries, "done": sum(e["status"] == "done" for e in entries)})
    return out


def given_tasks(viewer):
    """Manage tasks: the tasks the viewer gave that still run (administrators: everyone's given tasks)."""
    q = Task.query.filter(Task.business_id == viewer.business_id, Task.private.is_(False), Task.active.is_(True))
    if not viewer.has_role(Role.ADMIN):
        q = q.filter(Task.given_by_id == viewer.id)
    return q.order_by(Task.created_at.desc()).all()


def tick(user, task, day, note=None, photo=None, now=None):
    """Done (by the person it is for, on a day that has come)."""
    if task.user_id != user.id:
        raise TaskError("Only the person the task is for can tick it.")
    today = today_for(user, now)
    if day > today:
        raise TaskError("A day that hasn't come yet can't be ticked.")
    if task.repeat == "once":
        if TaskDone.query.filter_by(task_id=task.id).first():
            raise TaskError("This task is already done.")
    elif not task.due_on(day):
        raise TaskError("This task isn't on that day's list.")
    elif TaskDone.query.filter_by(task_id=task.id, day=day).first():
        raise TaskError("This task is already done for that day.")
    row = TaskDone(business_id=task.business_id, task_id=task.id, day=day, done_by_name=user.full_name,
                   late=task.repeat == "once" and task.due is not None and day > task.due,
                   done_at=now or datetime.now(timezone.utc))
    db.session.add(row)
    add_note(row, note, photo)
    return row


def add_note(row, note=None, photo=None):
    if note is not None:
        note = note.strip()
        if len(note) > NOTE_MAX:
            raise TaskError(f"Keep the note under {NOTE_MAX} characters.")
        row.note = note or None
    if photo is not None:
        row.photo, row.photo_code = photo, secrets.token_hex(8)


def week_numbers(business_id, first, last):
    """For the weekly report: each person's given tasks that week, done and missed (private tasks don't count). A
    repeating task counts on each of its days; a one-time task once, in the week of its date (done if ticked by the
    week's end)."""
    tasks = Task.query.filter(Task.business_id == business_id, Task.private.is_(False), Task.starts <= last).all()
    by_day, once = done_map(tasks, first, last)
    people = {}

    def count(task, hit):
        p = people.setdefault(task.user_id, {"name": task.user.full_name if task.user else "", "done": 0, "missed": 0})
        p["done" if hit else "missed"] += 1

    for t in tasks:
        if t.repeat == "once":
            if t.due and first <= t.due <= last:
                tick = once.get(t.id)
                count(t, bool(tick and tick.day <= last))
            continue
        day = max(first, t.starts)
        while day <= last:
            if t.due_on(day):
                count(t, (t.id, day) in by_day)
            day += timedelta(days=1)
    return sorted(people.values(), key=lambda p: (-p["done"], p["name"].lower()))
