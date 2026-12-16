from flask import has_request_context, request
from flask_login import current_user

from app.extensions import db
from app.models.business.audit import AuditLog


def audit(action, details="", user=None):
    """Record an action. Call before db.session.commit()."""
    actor = user
    if actor is None and current_user and current_user.is_authenticated:
        actor = current_user
    if actor is None:
        return
    db.session.add(
        AuditLog(
            business_id=actor.business_id,
            user_id=actor.id,
            action=action,
            details=details,
            ip_address=request.remote_addr if has_request_context() else None,
        )
    )
