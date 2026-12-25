"""To do for the Windows app (as the website: app/routes/business/todo). Changes go through the bridge
(/api/v1/web/todo/…), so the website's rules and messages apply.

    GET  /api/v1/todo?day=2026-12-24            my tasks for a day (+ team list for the New task pop-up)
    GET  /api/v1/todo/team?day=2026-12-24       managers and up: each person's given tasks for a day
    GET  /api/v1/todo/manage                     managers and up: the tasks they give"""
from datetime import datetime, timedelta

from flask import request
from flask_login import current_user

from app.models import Role
from app.models.business.task import DAY_NAMES
from app.routes.api import bp
from app.routes.api.pages import _need
from app.routes.api.reports import _clock
from app.routes.business.todo import services as todo


def _day(today):
    try:
        return datetime.strptime(request.args.get("day") or "", "%Y-%m-%d").date()
    except ValueError:
        return today


def _task(t):
    return {"code": t.code, "title": t.title, "details": t.details or "", "repeat": t.repeat, "days": t.day_numbers,
            "due": t.due.isoformat() if t.due else "", "private": t.private, "user_id": t.user_id,
            "user": t.user.full_name if t.user else "", "given_by": t.given_by_name,
            "mine_to_give": t.given_by_id == current_user.id, "can_change": todo.may_change(current_user, t)}


def _entry(e):
    tick = e["tick"]
    return {**_task(e["task"]), "status": e["status"], "late": e["late"],
            "done": None if not tick else {
                "id": tick.id, "day": tick.day.isoformat(), "at": _clock(tick.done_at), "by": tick.done_by_name,
                "note": tick.note or "", "late": tick.late,
                "photo": f"todo/done/{tick.id}/photo/{tick.photo_code}.jpg" if tick.photo_code else ""}}   # webFileUrl


def _nav(day, today):
    return {"day": day.isoformat(), "today": today.isoformat(), "is_today": day == today,
            "prev": (day - timedelta(days=1)).isoformat(), "next": (day + timedelta(days=1)).isoformat()}


def _people():
    return [{"id": u.id, "name": u.full_name, "me": u.id == current_user.id} for u in todo.team_of(current_user)] \
        if todo.can_give(current_user) else []


@bp.route("/todo")
def todo_mine():
    today = todo.today_for(current_user)
    day = _day(today)
    entries = todo.day_list(current_user, day)
    return {"nav": _nav(day, today), "entries": [_entry(e) for e in entries], "can_give": todo.can_give(current_user),
            "team": _people(), "day_names": list(DAY_NAMES), "me": current_user.id}


@bp.route("/todo/team")
def todo_team():
    no = _need(Role.MANAGER, "The team's tasks")
    if no:
        return no
    today = todo.today_for(current_user)
    day = _day(today)
    return {"nav": _nav(day, today), "team": _people(), "day_names": list(DAY_NAMES), "me": current_user.id,
            "people": [{"id": p["user"].id, "name": p["user"].full_name, "role": p["user"].role_label, "done": p["done"],
                        "entries": [_entry(e) for e in p["entries"]]} for p in todo.team_day(current_user, day)]}


@bp.route("/todo/manage")
def todo_manage():
    no = _need(Role.MANAGER, "Manage tasks")
    if no:
        return no
    today = todo.today_for(current_user)
    return {"tasks": [{**_task(t), "late": t.repeat == "once" and t.due < today and not t.done}
                      for t in todo.given_tasks(current_user)],
            "team": _people(), "day_names": list(DAY_NAMES), "me": current_user.id, "today": today.isoformat(),
            "admin": current_user.has_role(Role.ADMIN)}
