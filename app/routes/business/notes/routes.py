"""Notes: how each page works and what every term means (content in guide.py)."""
from flask import render_template
from flask_login import current_user

from app.models import Role
from app.routes.business.notes import bp
from app.routes.business.notes.guide import GUIDE
from app.routes.business.notes.trees import MARKS, TREE_TITLES, flatten
from app.utils.permissions import require_role
from app.utils import quotes


@bp.route("/")
@require_role(Role.VIEW_ONLY)
def index():
    # Administrators also see the "How much loss can we afford?" calculation with their own numbers
    cap = None
    if current_user.has_role(Role.ADMIN):
        from app.routes.business.finance.capacity import loss_capacity
        cap = loss_capacity(current_user.business_id)
    return render_template("business/notes/index.html", page_title="Notes", page_detail="How CountWell One works", guide=GUIDE, cap=cap,
                           marks=MARKS, tree_titles=TREE_TITLES, tree_words=flatten, quote=quotes.for_business(current_user.business_id),
                           my_quotes=quotes.own_list(_owner()), max_own=quotes.MAX_OWN,
                           can_edit_quotes=current_user.has_role(Role.MANAGER))


# ---------------------------------------------------------------- the business's own quotes of the day

def _owner():
    return {"business_id": current_user.business_id}


@bp.route("/quotes", methods=["POST"])
@require_role(Role.MANAGER)
def add_quote():
    """Add one of the business's own quotes (managers and administrators), from the pop-up on Notes."""
    from flask import flash, redirect, request, url_for

    from app.extensions import db
    from app.utils.audit import audit

    try:
        q = quotes.add_own(_owner(), request.form.get("text"), request.form.get("author"), current_user.full_name)
        audit("quote.add", f"Quote: {q.text[:80]}")
        db.session.commit()
        flash("Quote added. It takes its turn as the quote of the day.", "success")
    except quotes.QuoteError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("notes.index"))


@bp.route("/quotes/<int:qid>/edit", methods=["POST"])
@require_role(Role.MANAGER)
def edit_quote(qid):
    from flask import abort, flash, redirect, request, url_for

    from app.extensions import db

    q = quotes.own_quote(_owner(), qid) or abort(404)
    try:
        q.text, q.author = quotes.clean(request.form.get("text"), request.form.get("author"))
        db.session.commit()
        flash("Quote saved.", "success")
    except quotes.QuoteError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("notes.index"))


@bp.route("/quotes/<int:qid>/delete", methods=["POST"])
@require_role(Role.MANAGER)
def delete_quote(qid):
    from flask import abort, flash, redirect, url_for

    from app.extensions import db
    from app.utils.audit import audit

    q = quotes.own_quote(_owner(), qid) or abort(404)
    audit("quote.delete", f"Quote: {q.text[:80]}")
    db.session.delete(q)
    db.session.commit()
    flash("Quote deleted.", "success")
    return redirect(url_for("notes.index"))
