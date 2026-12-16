"""Working offline from the desktop app (app/utils/offline_lock.py).

    GET  /api/v1/offline              {"allowed", "lock": null | {"by", "since", "mine"}}
    POST /api/v1/offline/start        -> {"code", "lock"} (423 if someone else is offline)
    POST /api/v1/offline/status       {"code"} -> {"status": "active" | "synced" | "discarded"}
    POST /api/v1/offline/finish       {"code", "sent"}
"""
from flask import request
from flask_login import current_user

from app.extensions import db
from app.routes.api import bp, error
from app.utils import offline_lock


def _lock():
    info = offline_lock.lock_info(current_user)
    if info:
        info = {k: v for k, v in info.items() if k != "since_at"}
    return info


def offline_state(user):
    """For /me: may this person work offline, and is someone offline now."""
    info = offline_lock.lock_info(user)
    if info:
        info = {k: v for k, v in info.items() if k != "since_at"}
    return {"mode": bool(user.business.offline_mode), "allowed": offline_lock.may_go_offline(user), "lock": info}


@bp.route("/offline")
def offline_get():
    return offline_state(current_user)


@bp.route("/offline/start", methods=["POST"])
def offline_start():
    body = request.get_json(silent=True) or {}
    try:
        s = offline_lock.start(current_user, device=str(body.get("device") or "")[:60])
    except offline_lock.OfflineError as e:
        db.session.rollback()
        return error(423 if offline_lock.active_session(current_user.business_id) else 403, "offline_refused", str(e))
    db.session.commit()
    return {"code": s.code, "lock": _lock()}


@bp.route("/offline/status", methods=["POST"])
def offline_status():
    from app.models import OfflineSession

    code = str((request.get_json(silent=True) or {}).get("code") or "")
    s = OfflineSession.query.filter_by(code=code, business_id=current_user.business_id).first()
    if s is None or s.user_id != current_user.id:
        return error(404, "not_found", "This offline session isn't yours.")
    return {"status": s.status, "ended_by": s.ended_by_name or None}


@bp.route("/offline/finish", methods=["POST"])
def offline_finish():
    body = request.get_json(silent=True) or {}
    try:
        s = offline_lock.finish(current_user, str(body.get("code") or ""), body.get("sent") or 0)
    except offline_lock.OfflineError as e:
        db.session.rollback()
        return error(409, "offline_ended", str(e))
    db.session.commit()
    return {"status": s.status}
