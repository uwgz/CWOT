"""To do: My tasks (everyone), Team and Manage tasks (managers and administrators). Rules in services.py."""
from datetime import datetime, timedelta

from flask import Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Role, Task, TaskDone
from app.models.business.task import DAY_NAMES
from app.routes.business.todo import bp
from app.routes.business.todo import services as todo
from app.utils.audit import audit
from app.utils.images import ImageError, picture_jpeg
from app.utils.permissions import require_role
from app.utils.tenant import scoped

GIVE_ROLE = Role.MANAGER


def _day(text, today):
    try:
        return datetime.strptime(text or "", "%Y-%m-%d").date()
    except ValueError:
        return today


def _back(day=None):
    """Back to the page the form came from (one of ours), on the same day."""
    page = request.form.get("back") or ""
    if page not in ("todo.index", "todo.team", "todo.manage"):
        page = "todo.index"
    if page == "todo.manage":
        return redirect(url_for(page))
    return redirect(url_for(page, day=day.isoformat()) if day else url_for(page))


def _task(code):
    task = scoped(Task).filter(Task.code == code).first_or_404()
    if task.private and task.user_id != current_user.id:
        abort(404)
    return task


def _days_around(day, today):
    return {"day": day, "today": today, "prev": day - timedelta(days=1), "next": day + timedelta(days=1),
            "is_today": day == today}


@bp.route("/")
@require_role(Role.VIEW_ONLY)
def index():
    today = todo.today_for(current_user)
    day = _day(request.args.get("day"), today)
    entries = todo.day_list(current_user, day)
    return render_template("business/todo/index.html", page_title="To do", entries=entries, picked=_days_around(day, today),
                           done=sum(e["status"] == "done" for e in entries), day_names=DAY_NAMES,
                           team=todo.team_of(current_user) if todo.can_give(current_user) else [])


@bp.route("/team")
@require_role(GIVE_ROLE)
def team():
    today = todo.today_for(current_user)
    day = _day(request.args.get("day"), today)
    people = todo.team_day(current_user, day)
    return render_template("business/todo/team.html", page_title="To do", people=people, picked=_days_around(day, today),
                           total=sum(len(p["entries"]) for p in people), done=sum(p["done"] for p in people),
                           day_names=DAY_NAMES, team=todo.team_of(current_user))


@bp.route("/manage")
@require_role(GIVE_ROLE)
def manage():
    return render_template("business/todo/manage.html", page_title="To do", tasks=todo.given_tasks(current_user),
                           team=todo.team_of(current_user), day_names=DAY_NAMES, today=todo.today_for(current_user))


@bp.route("/tasks", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def new_task():
    try:
        task = todo.save_task(current_user, request.form)
        db.session.flush()
    except todo.TaskError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back()
    audit("task.new", f"{task.title} → {task.user.full_name if task.user else ''}" if not task.private else "own task")
    todo.assigned_alert(task, current_user)
    db.session.commit()
    who = "your list" if task.user_id == current_user.id else task.user.full_name
    flash(f"Task added to {who}.", "success")
    return _back()


@bp.route("/tasks/<code>/edit", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def edit_task(code):
    task = _task(code)
    if not todo.may_change(current_user, task):
        abort(403)
    try:
        todo.save_task(current_user, request.form, task)
    except todo.TaskError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back()
    db.session.commit()
    flash("Task saved.", "success")
    return _back()


@bp.route("/tasks/<code>/delete", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def delete_task(code):
    """Never ticked: gone. Ticked before: stopped, so the history and the weekly reports keep it."""
    task = _task(code)
    if not todo.may_change(current_user, task):
        abort(403)
    title = task.title
    if task.done:
        task.active = False
    else:
        db.session.delete(task)
    audit("task.delete", title if not task.private else "own task")
    db.session.commit()
    flash(f"{title}: deleted.", "success")
    return _back()


@bp.route("/tasks/<code>/done", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def tick(code):
    task = _task(code)
    today = todo.today_for(current_user)
    day = _day(request.form.get("day"), today)
    try:
        todo.tick(current_user, task, day)
    except todo.TaskError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back(day)
    db.session.commit()
    return _back(day)


@bp.route("/tasks/<code>/undo", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def untick(code):
    """Ticked by mistake: the person themselves, the same day."""
    task = _task(code)
    today = todo.today_for(current_user)
    day = _day(request.form.get("day"), today)
    row = TaskDone.query.filter_by(task_id=task.id, day=day).first()
    if row is None or task.user_id != current_user.id or row.day != today:
        flash("Only today's ticks can be undone, by the person who ticked.", "error")
        return _back(day)
    db.session.delete(row)
    db.session.commit()
    return _back(day)


@bp.route("/done/<int:done_id>/note", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def note(done_id):
    row = scoped(TaskDone).filter(TaskDone.id == done_id).first_or_404()
    if row.task.user_id != current_user.id:
        abort(403)
    photo = None
    upload = request.files.get("photo")
    try:
        if upload and upload.filename:
            photo = picture_jpeg(upload, 1200)
        todo.add_note(row, request.form.get("note", ""), photo)
    except (ImageError, todo.TaskError) as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back(row.day)
    db.session.commit()
    flash("Note saved.", "success")
    return _back(row.day)


@bp.route("/done/<int:done_id>/photo/<code>.jpg")
@require_role(Role.VIEW_ONLY)
def photo(done_id, code):
    row = scoped(TaskDone).filter(TaskDone.id == done_id, TaskDone.photo_code == code).first_or_404()
    task = row.task
    mine = task.user_id == current_user.id
    if not mine and (task.private or not any(u.id == task.user_id for u in todo.team_of(current_user))):
        abort(404)
    data = row.photo
    if not data:
        abort(404)
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})
