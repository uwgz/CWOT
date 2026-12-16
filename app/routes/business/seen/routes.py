"""POST /seen/<kind>/<id> — tick or untick the eye (administrators only). Answers JSON for the page script."""
from flask import abort, jsonify, redirect, request
from flask_login import current_user

from app.extensions import db
from app.models import Role
from app.routes.business.seen import bp
from app.routes.business.seen.services import KINDS, get_record, set_seen
from app.utils.audit import audit
from app.utils.permissions import require_role


@bp.route("/<kind>/<int:record_id>", methods=["POST"])
@require_role(Role.ADMIN)
def toggle(kind, record_id):
    if kind not in KINDS:
        abort(404)
    record = get_record(current_user.business_id, kind, record_id)
    if record is None:
        abort(404)
    seen = request.form.get("seen", "1") == "1"
    mark = set_seen(current_user, kind, record, seen)
    audit("seen" if seen else "unseen", f"{kind} {record_id}")
    db.session.commit()
    if request.accept_mimetypes.best == "application/json" or request.headers.get("X-Requested-With") == "fetch":
        return jsonify(seen=mark is not None,
                       tip=f"Seen by {current_user.first_name} · {mark.seen_at:%b} {mark.seen_at.day}" if mark else "Not seen yet")
    back = request.referrer or "/"
    return redirect(back if back.startswith(request.host_url) or back.startswith("/") else "/")
