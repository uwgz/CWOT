from functools import wraps

from flask import abort, current_app, redirect, url_for
from flask_login import current_user


def is_personal_user(user=None):
    """True for a signed-in CountWell Personal user (not staff of a business, not the platform)."""
    user = user or current_user
    return bool(user and user.is_authenticated and getattr(user, "kind", "") == "personal")


def personal_login_required(view):
    """Route decorator: a signed-in CountWell Personal user."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not is_personal_user():
            from flask import request

            from app.utils.security import safe_next_url
            back = safe_next_url(request.full_path.rstrip("?")) if request.method == "GET" else None
            return redirect(url_for("personal.auth.login", next=back))
        return view(*args, **kwargs)
    return wrapped


def business_login_required(view):
    """Route decorator: signed in to a business, any role (auditors too). A personal user goes to their own pages."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return current_app.login_manager.unauthorized()
        if getattr(current_user, "kind", "") != "business":
            if is_personal_user():
                return redirect(url_for("personal.dashboard.index"))
            abort(404)
        return view(*args, **kwargs)
    return wrapped


def require_role(minimum):
    """Route decorator: signed in with at least this role."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return current_app.login_manager.unauthorized()
            if is_personal_user():                                  # a personal user, not staff of a business
                return redirect(url_for("personal.dashboard.index"))
            if not current_user.has_role(minimum):
                abort(403)
            return view(*args, **kwargs)

        wrapped.min_role = minimum
        return wrapped

    return decorator


def auditor_required(view):
    """Route decorator: signed in as an auditor (Role.AUDITOR). Others go to their own pages: administrators to
    Surveys → Audits, everyone else to their start page."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return current_app.login_manager.unauthorized()
        if is_personal_user():
            return redirect(url_for("personal.dashboard.index"))
        if not getattr(current_user, "is_auditor", False):
            from app.models import Role

            if current_user.has_role(Role.ADMIN):
                return redirect(url_for("audits.index"))
            abort(403)
        return view(*args, **kwargs)

    return wrapped
