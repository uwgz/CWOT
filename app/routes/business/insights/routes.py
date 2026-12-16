"""Business AI suggests page: the suggestions of the signed-in branch (app/insights/service.py), "Refresh", the
terms (an administrator agrees once for the company and its branches) and the suppliers' delivery times."""
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf import FlaskForm

from app.extensions import db
from app.insights import service
from app.models import Product, Role
from app.routes.business.insights import bp
from app.utils import features, ratelimit
from app.utils.permissions import require_role
from app.utils.tenant import scoped


def _back():
    return redirect(url_for("insights.index"))


@bp.route("")
@require_role(Role.MANAGER)
def index():
    from app.routes.platform.subscriptions import fee_currency

    business = current_user.business
    state = features.state(business.company, "ai")
    agreed = service.business_agreed(business)
    p = service.business_page(current_user) if state["on"] and agreed else None
    return render_template("business/insights/index.html", state=state, agreed=agreed, p=p, fee_cur=fee_currency(),
                           is_admin=current_user.has_role(Role.ADMIN), page_title="AI suggests",
                           analysis_code=service.analysis_code())


@bp.route("/<code>")
@require_role(Role.MANAGER)
def analysis(code):
    """"View full analysis": every number behind the suggestions, worked out now (nothing is saved: the numbers
    change with every sale), at a new random code each time (service.analysis_code), in a new tab."""
    from flask import abort

    if not service.is_analysis_code((code or "").lower()):
        abort(404)
    if not (service.business_has_access(current_user) and service.business_agreed(current_user.business)):
        return _back()
    return render_template("business/insights/full.html", f=service.business_full(current_user),
                           page_title="Full analysis")


@bp.route("/agree", methods=["POST"])
@require_role(Role.ADMIN)
def agree():
    if FlaskForm().validate_on_submit() and request.form.get("agree") == "1":
        from app.models.mixins import utc_naive
        company = current_user.business.company
        company.ai_terms_at, company.ai_terms_by = utc_naive(), (current_user.full_name or current_user.username)[:120]
        db.session.commit()
    else:
        flash("Tick the box to agree to the AI suggests terms first.", "error")
    return _back()


@bp.route("/refresh", methods=["POST"])
@require_role(Role.MANAGER)
def refresh():
    if not (service.business_has_access(current_user) and service.business_agreed(current_user.business)
            and FlaskForm().validate_on_submit()):
        return _back()
    who = ratelimit.hashed("ai_refresh", f"b:{current_user.business_id}")
    if ratelimit.hit("ai_refresh", who=who) > ratelimit.LIMITS["ai_refresh"][0]:
        flash("Refreshed often already: try again in an hour. The numbers are always up to date anyway.", "error")
        return _back()
    service.business_page(current_user, fresh=True)
    flash("Suggestions refreshed.", "success")
    return _back()


@bp.route("/delivery", methods=["POST"])
@require_role(Role.MANAGER)
def delivery():
    """How many days each supplier takes (by SKU): the reorder points use it. Empty: 7 days."""
    if not (service.business_has_access(current_user) and FlaskForm().validate_on_submit()):
        return _back()
    changed = 0
    for key, raw in request.form.items():
        if not key.startswith("lead_"):
            continue
        product = scoped(Product).filter(Product.sku == key[5:]).first()
        if product is None:
            continue
        raw = (raw or "").strip()
        if not raw:
            product.lead_days = None
        else:
            try:
                days = int(raw)
            except ValueError:
                flash("Delivery times are whole numbers of days.", "error")
                return _back()
            if not 0 <= days <= 365:
                flash("A delivery time is between 0 and 365 days.", "error")
                return _back()
            product.lead_days = days
        changed += 1
    db.session.commit()
    if changed:
        flash("Delivery times saved.", "success")
    return _back()
