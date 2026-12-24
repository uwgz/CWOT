"""Goal: three tabs. Goals (the active goal and its progress, completed goals; set / complete / delete), Trackers
(tables of items × periods with + and − amounts, see trackers.py) and the Goal calculator (a page that works out in
the browser how long a goal takes; nothing is sent or saved)."""
from datetime import timedelta

from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from app.routes.personal.dashboard import services as dashboard
from app.routes.personal.goals import bp
from app.routes.personal.goals import services, trackers
from app.routes.personal.goals.forms import GoalForm, GoalModeForm
from app.routes.personal.goals.services import GoalError
from app.utils.currency import RATES, base_currency, rates_to_base
from app.utils.forms import first_error
from app.utils.permissions import personal_login_required


def _back():
    return redirect(url_for("personal.goals.index"))


@bp.route("")
@personal_login_required
def index():
    from app.routes.personal.goals import plan as goal_plan
    from app.utils.timezones import personal_today

    s = dashboard.summary(current_user)
    goal = services.active_goal(current_user)
    today = personal_today(current_user)
    return render_template("personal/goals/index.html", s=s, goal=goal, plan=goal_plan.make(current_user, s, goal),
                           date_min=(today + timedelta(days=28)).isoformat(),
                           date_max=today.replace(year=today.year + 30, day=min(today.day, 28)).isoformat(),
                           history=services.goal_history(current_user), rates=rates_to_base(), base=base_currency())


@bp.route("/calculator")
@personal_login_required
def calculator():
    return render_template("personal/goals/calculator.html")


@bp.route("/trackers")
@personal_login_required
def trackers_page():
    return render_template("personal/goals/trackers.html",
                           trackers=[trackers.card(t) for t in trackers.trackers_of(current_user)],
                           currencies=sorted(RATES), base=base_currency())


@bp.route("/set", methods=["POST"])
@personal_login_required
def set_goal():
    form = GoalForm()
    if form.validate_on_submit():
        try:
            services.set_goal(current_user, form.amount.data, form.target_date.data)
            flash("Goal saved. Your plan is below.")
        except GoalError as e:
            flash(str(e))
    else:
        flash(first_error(form))
    return _back()


@bp.route("/complete", methods=["POST"])
@personal_login_required
def complete():
    try:
        services.complete_goal(current_user)
        flash("Goal completed. Set your next one when you are ready.")
    except GoalError as e:
        flash(str(e))
    return _back()


@bp.route("/mode", methods=["POST"])
@personal_login_required
def mode():
    form = GoalModeForm()
    try:
        if form.validate_on_submit():
            services.set_goal_mode(current_user, form.cash_only.data == "1")
    except GoalError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:gid>/delete", methods=["POST"])
@personal_login_required
def delete(gid):
    try:
        services.delete_goal(current_user, gid)
        flash("Completed goal deleted.")
    except GoalError as e:
        flash(str(e))
    return _back()


# ---------------------------------------------------------------- trackers

def _tracker_or_404(code):
    tracker = trackers.get(current_user, code)
    if tracker is None:
        abort(404)
    return tracker


@bp.route("/trackers/new", methods=["POST"])
@personal_login_required
def new_tracker():
    try:
        tracker = trackers.create(current_user, request.form.get("title"), request.form.get("currency"))
    except trackers.TrackerError as e:
        flash(str(e))
        return _back()
    return redirect(url_for("personal.goals.tracker", code=tracker.code))


@bp.route("/trackers/<code>")
@personal_login_required
def tracker(code):
    t = _tracker_or_404(code)
    return render_template("personal/goals/tracker.html", tracker=t, data=t.data,
                           limits=trackers.LIMITS)


@bp.route("/trackers/<code>/save", methods=["POST"])
@personal_login_required
def save_tracker(code):
    """Saves the whole table (JSON); the page calls this as you type."""
    t = _tracker_or_404(code)
    body = request.get_json(silent=True) or {}
    try:
        trackers.save(t, body.get("data"), body.get("title"))
    except trackers.TrackerError as e:
        return jsonify(ok=False, error=str(e)), 422
    return jsonify(ok=True, data=t.data, title=t.title)


@bp.route("/trackers/<code>/delete", methods=["POST"])
@personal_login_required
def delete_tracker(code):
    t = _tracker_or_404(code)
    title = t.title
    trackers.delete(t)
    flash(f"Tracker {title} deleted.")
    return redirect(url_for("personal.goals.trackers_page"))
