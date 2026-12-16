"""Platform → Downloads: how many computers each business may use the desktop app on (that many codes). Given codes
can't be taken back, so the number can't go below them."""
from flask import current_app, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import Business
from app.routes.platform import bp
from app.routes.platform.routes import _shared, platform_required
from app.utils import desktop_seats
from app.utils.refs import business_or_404


@bp.route("/downloads")
@platform_required
def downloads():
    """One row per business with the desktop app; its codes are on its own page (below)."""
    rows = []
    for b in Business.query.filter(Business.parent_id.is_(None)).order_by(Business.name):
        have = desktop_seats.codes(b)
        if not have and not b.desktop_on:
            continue
        last = max((c.last_used_at for c in have if c.last_used_at), default=None)
        rows.append({"business": b, "count": len(have), "given": sum(1 for c in have if c.user_id), "on": b.desktop_on,
                     "downloads": sum(c.uses or 0 for c in have), "last": last})
    ready = bool(current_app.config.get("DESKTOP_REPO") and current_app.config.get("GITHUB_TOKEN"))
    return render_template("platform/downloads.html", page="downloads", rows=rows, ready=ready, **_shared())


@bp.route("/downloads/<ref>")
@platform_required
def downloads_business(ref):
    """One business: its number of computers, and each code — who has it, since when, how often downloaded."""
    business = business_or_404(ref)
    have = desktop_seats.codes(business)
    given = [c for c in have if c.user_id]
    return render_template("platform/downloads_business.html", page="downloads", b=business, given=given,
                           unused=len(have) - len(given), count=len(have),
                           downloads=sum(c.uses or 0 for c in given), **_shared())


@bp.route("/downloads/<ref>/computers", methods=["POST"])
@platform_required
def downloads_computers(ref):
    business = business_or_404(ref)
    try:
        n = desktop_seats.set_count(business, request.form.get("seats"))
        db.session.commit()
    except desktop_seats.SeatError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("platform.downloads_business", ref=business.username))
    flash(f"{business.name} may now use the desktop app on {n} computer{'s' if n != 1 else ''}.", "success")
    return redirect(url_for("platform.downloads_business", ref=business.username))
