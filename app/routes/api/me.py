"""Who is signed in, what they may open, the numbers on the top bar; staying signed in; a first password.

    GET  /api/v1/me                 -> the person, their business, the pages they may open, unread counts
    POST /api/v1/keepalive          (the app, while someone types or clicks: resets the 60 minutes)
    GET  /api/v1/changed            -> {"v": …} the business's "last change" stamp (app/utils/live.py)
    POST /api/v1/account/password   {"current", "new"} -> {"me": …}
"""
from flask import g, request
from flask_login import current_user

from app.extensions import db
from app.models import Role
from app.routes.api import bp, error
from app.utils.timezones import business_today

# The website's pages as the desktop app knows them ("ready": built in the app).
READY = {"dashboard", "sales", "partners", "stock", "manufacture", "finance", "insights", "reports", "employees", "org", "documents",
         "surveys", "notes", "settings"}


def me_payload(user):
    from app.navigation import SECTIONS, visible_nav
    from app.routes.api.auth import business_card
    from app.routes.business.seen.services import shell_counts

    from app.utils.greeting import greeting

    counts = shell_counts(user, user.has_role(Role.ADMIN))
    return {
        "greeting": greeting(user),
        "user": {"id": user.id, "name": user.full_name, "first_name": user.first_name, "username": user.username,
                 "email": user.email, "role": user.role, "role_label": user.role_label,
                 "must_change_password": bool(user.must_change_password),
                 "photo": bool(user.photo_version), "photo_version": user.photo_version or 0},
        "business": business_card(user.business.company),
        # branches (app/utils/branch_access.py): the one this sign-in works in, and where else the person may work
        "branch": {"key": user.business.branch_key, "name": user.business.branch_label},
        "branches": [{"key": b.branch_key, "name": b.branch_label, "here": b.id == user.business_id}
                     for b, _ in _places(user)],
        # "badge": the count next to a page (administrators: sales and purchases not yet seen)
        "pages": [{"key": item["key"], "label": item["label"], "icon": item["icon"], "group": item["group"],
                   "section": item["section"],
                   "ready": item["key"] in READY, "badge": (counts[1] or {}).get(item["key"], 0)}
                  for item in visible_nav(user)],
        "sections": {key: {"label": label, "icon": icon} for key, (label, icon) in SECTIONS.items()},
        "counts": {"notifications": counts[0], "messages": counts[2] if len(counts) > 2 else 0},
        "web": request.url_root.rstrip("/") + f"/{user.business.company.username}",
        "clock": _clock(user),
        "offline": _offline(user),
        "zone_pending": not user.business.timezone,
    }


def _places(user):
    from app.utils.branch_access import places
    found = places(user)
    return found if len(found) > 1 else []


@bp.route("/branches/summary")
def branches_summary():
    """All branches, totals only (company administrators), as the website's All branches: this month's sales and
    money, what customers still owe, stock (app/routes/business/branches/routes.py summary_rows)."""

    from app.routes.api import error
    from app.routes.business.branches.routes import summary_rows
    from app.utils import branch_access
    from app.utils.money import major_number

    if not branch_access.is_company_admin(current_user.account):
        return error(403, "forbidden", "All branches is for the company's administrators.")
    company, today = current_user.business.company, business_today()
    rows, total = summary_rows(company, today)
    cur = company.currency
    money = ("sales", "money_in", "money_out", "owed", "stock")

    def clean(r):
        return {k: (major_number(v, cur) if k in money else v) for k, v in r.items() if k not in ("branch",)}

    return {"currency": cur, "month_label": f"{today:%B %Y}",
            "rows": [dict(clean(r), key=r["branch"].branch_key, name=r["branch"].branch_label) for r in rows],
            "total": clean(total)}


@bp.route("/branches/<slug>", methods=["POST"])
def switch_branch(slug):
    """Work in another branch: a new sign-in (token) for the person's row there, and its "me"."""
    from app.routes.api import tokens
    from app.utils import branch_access, branches

    branch = branches.find(current_user.business.company, slug)
    row = branch_access.row_in(current_user._get_current_object(), branch) if branch is not None else None
    if row is None:
        return error(404, "no_branch", "You don't work in that branch.")
    token = tokens.create(row, str((request.get_json(silent=True) or {}).get("device") or "Windows desktop app"))
    from app.utils import one_device
    if one_device.on():                          # the sign-in for the branch it leaves stops working
        one_device._revoke_tokens(row, keep=tokens._hash(token))
    g._login_user = row
    db.session.commit()
    return {"token": token, "me": me_payload(row)}


def _offline(user):
    """Working offline (app/utils/offline_lock.py): may this person, and is someone offline now."""
    try:
        from app.routes.api.offline import offline_state

        return offline_state(user)
    except Exception:  # noqa: BLE001 - never stops the app from opening
        return {"mode": False, "allowed": False, "lock": None}


def _clock(user):
    """Settings → Clock in: required (nothing else until clocked in today) or a reminder once a day (the app keeps
    which day it reminded). Like app/routes/business/reports/punch.py, should_remind."""
    from app.routes.business.reports.punch import clocked_in_today
    from app.utils.timezones import local_now

    try:
        return {"required": bool(user.business.clock_in_required), "in_today": clocked_in_today(user),
                "today": local_now(user).date().isoformat()}
    except Exception:  # noqa: BLE001 - never stops the app from opening
        return {"required": False, "in_today": True, "today": ""}


@bp.route("/me")
def me():
    return me_payload(current_user)


@bp.route("/photo")
def photo():
    """The signed-in person's profile picture (the app loads it with its token, so it can't be an <img> address)."""
    from flask import abort, send_file
    from io import BytesIO

    user = current_user._get_current_object()
    data = user.photo if user.photo_version else None
    if not data:
        abort(404)
    response = send_file(BytesIO(data), mimetype="image/jpeg", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.route("/keepalive", methods=["POST"])
def keepalive():
    """The token's "last used" is written by the check itself (app/routes/api/tokens.py)."""
    return {"ok": True}


@bp.route("/changed")
def changed():
    """The business's "last change" stamp (app/utils/live.py). The app asks every 10 seconds in the background and
    reloads, or offers Refresh while someone is typing (desktop/app/src/shell/Live.tsx)."""
    from flask import jsonify

    from app.utils.live import joined, stamp

    response = jsonify(v=stamp(current_user.business_id), **joined(current_user, request.args.get("joined", type=int)))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/account/password", methods=["POST"])
def change_password():
    from app.routes.business.notifications.services import password_changed_alert
    from app.routes.api import tokens
    from app.utils.audit import audit
    from app.utils.security import password_problems

    data = request.get_json(silent=True) or {}
    current, new = str(data.get("current") or "")[:200], str(data.get("new") or "")[:200]
    user = current_user._get_current_object()
    if not user.check_password(current):
        return error(422, "wrong_password", "That isn't your current password.", field="current")
    problems = password_problems(new)
    if problems:
        return error(422, "weak_password", "Use " + ", ".join(problems) + ".", field="new")
    if new == current:
        return error(422, "same_password", "Choose a password different from the current one.", field="new")
    forced = user.must_change_password
    user.set_password(new)
    if not forced:
        password_changed_alert(user)
    user.must_change_password = False
    g.api_token.password_mark = tokens.password_mark(user)     # this app stays signed in; other devices don't
    audit("password_changed", "desktop app")
    db.session.commit()
    return {"me": me_payload(user)}
