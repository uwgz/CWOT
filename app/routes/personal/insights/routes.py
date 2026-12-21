"""AI suggests page: the suggestions (app/insights/service.py), "Refresh", the goal's target date and the terms."""
from datetime import date

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf import FlaskForm

from app.extensions import db
from app.insights import service
from app.routes.personal.insights import bp
from app.utils import features, ratelimit
from app.utils.permissions import personal_login_required
from app.utils.timezones import personal_today


def _back():
    return redirect(url_for("personal.insights.index"))


def _render(p=None):
    from app.routes.platform.subscriptions import fee_currency

    state = features.personal_state(current_user, "ai")
    return render_template("personal/insights/index.html", state=state, p=p, agreed=service.agreed(current_user),
                           fee_cur=fee_currency())


@bp.route("")
@personal_login_required
def index():
    if not service.has_access(current_user) or not service.agreed(current_user):
        return _render()
    return _render(service.page(current_user))


@bp.route("/agree", methods=["POST"])
@personal_login_required
def agree():
    if FlaskForm().validate_on_submit() and request.form.get("agree") == "1":
        from app.models.mixins import utc_naive
        current_user.ai_terms_at = utc_naive()
        db.session.commit()
    else:
        flash("Tick the box to agree to the AI suggests terms first.")
    return _back()


@bp.route("/refresh", methods=["POST"])
@personal_login_required
def refresh():
    if not (service.has_access(current_user) and service.agreed(current_user) and FlaskForm().validate_on_submit()):
        return _back()
    who = ratelimit.hashed("ai_refresh", f"p:{current_user.id}")
    if ratelimit.hit("ai_refresh", who=who) > ratelimit.LIMITS["ai_refresh"][0]:
        flash("Refreshed often already: try again in an hour. Your numbers are always up to date anyway.")
        return _back()
    service.page(current_user, fresh=True)
    flash("Suggestions refreshed.")
    return _back()


@bp.route("/target", methods=["POST"])
@personal_login_required
def target():
    """The date the person wants to reach their goal by (empty: as soon as possible)."""
    from app.routes.personal.goals.services import active_goal

    g = active_goal(current_user)
    if g is None or not FlaskForm().validate_on_submit():
        return _back()
    raw = (request.form.get("target") or "").strip()
    if not raw:
        g.target_date = None
    else:
        try:
            when = date.fromisoformat(raw)
        except ValueError:
            flash("That date isn't valid.")
            return _back()
        if when <= personal_today():
            flash("Pick a date after today.")
            return _back()
        g.target_date = when
    db.session.commit()
    return _back()
