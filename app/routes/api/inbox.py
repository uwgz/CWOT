"""Messages, notifications and the profile in the desktop app (the website's rules).

    GET  /api/v1/messages             GET /api/v1/messages/<code>?after=&first=
    POST /api/v1/messages/<code>      {"body", "reply_to"}       POST /api/v1/messages/<code>/delete {"id"}
    POST /api/v1/messages/color       {"what": "mine"|"theirs"|"bg", "value"}  (administrators)
    GET  /api/v1/notifications        POST /api/v1/notifications/<id>/read | /<id>/delete | /read-all | /delete-read
    GET  /api/v1/profile
"""
from flask import current_app, request
from flask_login import current_user

from app.extensions import db
from app.models import Notification, Role
from app.models.mixins import as_utc, utcnow
from app.routes.api import bp, error
from app.utils.tenant import scoped


def _iso(dt):
    return as_utc(dt).isoformat() if dt else None


def _forget_counts():
    cache = current_app.extensions.get("cw_shell_cache")
    if cache is not None:
        cache.pop(("business", current_user.id), None)


# ================================================================ Messages

def _message(m, me, admin):
    reply = m.reply_to
    return {"id": m.id, "mine": m.sender_id == me.id, "sender": m.sender_name, "sender_id": m.sender_id,
            "body": "" if m.deleted_at else m.body, "at": _iso(m.created_at), "deleted": m.deleted_at is not None,
            "deleted_by_admin": bool(m.deleted_by_admin),
            "reply": None if reply is None else {"id": reply.id, "sender": reply.sender_name,
                                                 "body": "" if reply.deleted_at else reply.body[:140],
                                                 "deleted": reply.deleted_at is not None},
            "delete_until": m.delete_until(me, admin)}


def _peer(code):
    from app.routes.business.messages.services import peer_of

    peer_id, other = peer_of(current_user, code)
    return peer_id, other


@bp.route("/messages")
def messages_list():
    from app.models.business.message import CHAT_BG, CHAT_MINE, CHAT_THEIRS, DELETE_MINUTES, EVERYONE, MESSAGE_MAX
    from app.routes.business.messages.services import conversations, unread_count

    if not current_user.has_role(Role.VIEW_ONLY):
        return error(403, "forbidden", "Messages are not part of your role.")
    me = current_user._get_current_object()
    business = me.business
    rows = []
    for c in conversations(me):
        last = c["last"]
        rows.append({"code": c["code"], "name": c["name"], "everyone": c["peer"] == EVERYONE, "unread": c["unread"],
                     "role": c["user"].role_label if c["user"] else None,
                     "last": None if last is None else {"body": "" if last.deleted_at else last.body[:120],
                                                        "mine": last.sender_id == me.id, "sender": last.sender_name,
                                                        "at": _iso(last.created_at), "deleted": last.deleted_at is not None}})
    return {"conversations": rows, "unread": unread_count(me), "admin": me.has_role(Role.ADMIN),
            "delete_minutes": DELETE_MINUTES, "most": MESSAGE_MAX,
            "colors": {"mine": business.chat_mine, "theirs": business.chat_theirs, "bg": business.chat_bg},
            "choices": {"mine": CHAT_MINE, "theirs": CHAT_THEIRS, "bg": CHAT_BG},
            "photo": business.chat_photo_version or 0}


@bp.route("/messages/<code>")
def messages_thread(code):
    from app.models.business.message import EVERYONE
    from app.routes.business.messages.services import deleted_since, mark_read, readers, thread, unread_count

    peer_id, other = _peer(code)
    if peer_id is None:
        return error(404, "no_conversation", "This conversation isn't there.")
    me = current_user._get_current_object()
    admin = me.has_role(Role.ADMIN)
    after = request.args.get("after", 0, type=int)
    rows = thread(me, peer_id, after=after)
    if rows:
        mark_read(me, peer_id, rows[-1].id)
        db.session.commit()
        _forget_counts()
    return {"title": "Everyone" if peer_id == EVERYONE else other.full_name,
            "role": None if peer_id == EVERYONE else other.role_label,
            "messages": [_message(m, me, admin) for m in rows],
            "reads": [{"name": n, "last": last} for n, last in readers(me, peer_id)],
            "deleted": deleted_since(me, peer_id, request.args.get("first", 0, type=int)),
            "last": rows[-1].id if rows else after, "unread": unread_count(me)}


@bp.route("/messages/<code>", methods=["POST"])
def messages_send(code):
    from app.routes.business.messages.services import MessageError, send

    peer_id, _ = _peer(code)
    if peer_id is None:
        return error(404, "no_conversation", "This conversation isn't there.")
    data = request.get_json(silent=True) or {}
    me = current_user._get_current_object()
    try:
        msg = send(me, peer_id, str(data.get("body") or ""), reply_to=data.get("reply_to"))
    except MessageError as e:
        return error(422, "invalid", str(e))
    db.session.commit()
    _forget_counts()
    return {"message": _message(msg, me, me.has_role(Role.ADMIN))}


@bp.route("/messages/<code>/delete", methods=["POST"])
def messages_delete(code):
    from app.routes.business.messages.services import MessageError, delete_message, find_in_thread

    peer_id, _ = _peer(code)
    if peer_id is None:
        return error(404, "no_conversation", "This conversation isn't there.")
    me = current_user._get_current_object()
    msg = find_in_thread(me, peer_id, (request.get_json(silent=True) or {}).get("id"))
    if msg is None:
        return error(404, "no_message", "This message isn't there.")
    try:
        delete_message(me, msg, me.has_role(Role.ADMIN))
    except MessageError as e:
        return error(422, "invalid", str(e))
    db.session.commit()
    _forget_counts()
    return {"ok": True, "id": msg.id}


@bp.route("/messages/color", methods=["POST"])
def messages_color():
    from app.models.business.message import CHAT_BG, CHAT_MINE, CHAT_THEIRS

    if not current_user.has_role(Role.ADMIN):
        return error(403, "forbidden", "Only administrators choose the chat colours.")
    data = request.get_json(silent=True) or {}
    what, value = data.get("what"), str(data.get("value") or "").lower()
    choices = {"mine": CHAT_MINE, "theirs": CHAT_THEIRS, "bg": CHAT_BG}.get(what)
    if choices is None:
        return error(400, "invalid", "Unknown colour.")
    setattr(current_user.business, f"chat_{what}", value if value in choices else None)
    db.session.commit()
    return {"ok": True}


# ================================================================ Notifications

PAGES = {"dashboard": "dashboard", "sales": "sales", "stock": "stock", "finance": "finance", "messages": "messages",
         "notifications": "notifications", "employees": "employees", "org-chart": "org", "reports": "reports",
         "work-reports": "reports", "documents": "documents", "surveys": "surveys", "notes": "notes",
         "settings": "settings"}


def _where(link):
    """A notification's link: a page of the desktop app ({"page": "sales"}) or a website address ({"web": "/…"})."""
    from app.utils.security import current_link
    from app.utils.workspace import workspace_link
    from config import BUSINESS_PREFIX

    path = workspace_link(current_link(link, BUSINESS_PREFIX)) if link else None
    if not path:
        return {}
    parts = [p for p in path.split("?")[0].split("/") if p]
    page = parts[1] if len(parts) > 1 else None
    if page in PAGES:
        return {"page": PAGES[page]}
    return {"web": path}


@bp.route("/notifications")
def notifications_list():
    from app.routes.business.notifications.services import sync_alerts

    sync_alerts(current_user.business_id)
    db.session.commit()
    items = (scoped(Notification).filter_by(user_id=current_user.id, deleted_at=None)
             .order_by(Notification.id.desc()).limit(100).all())
    return {"items": [{"id": n.id, "title": n.title, "body": n.body or "", "kind": n.kind, "icon": n.icon,
                       "color": n.color, "read": n.read_at is not None, "at": _iso(getattr(n, "created_at", None)),
                       **_where(n.link)} for n in items]}


def _note(note_id):
    return scoped(Notification).filter_by(id=note_id, user_id=current_user.id, deleted_at=None).first()


@bp.route("/notifications/<int:note_id>/read", methods=["POST"])
def notification_read(note_id):
    n = _note(note_id)
    if n is None:
        return error(404, "gone", "This notification isn't there any more.")
    if n.read_at is None:
        n.read_at = utcnow()
        db.session.commit()
        _forget_counts()
    return {"ok": True}


@bp.route("/notifications/<int:note_id>/delete", methods=["POST"])
def notification_delete(note_id):
    from app.routes.business.notifications.services import delete_notifications

    if not delete_notifications(current_user, note_id):
        return error(404, "gone", "This notification isn't there any more.")
    db.session.commit()
    _forget_counts()
    return {"ok": True}


@bp.route("/notifications/read-all", methods=["POST"])
def notifications_read_all():
    from app.routes.business.notifications.services import mark_all_read

    mark_all_read(current_user)
    db.session.commit()
    _forget_counts()
    return {"ok": True}


@bp.route("/notifications/delete-read", methods=["POST"])
def notifications_delete_read():
    from app.routes.business.notifications.services import delete_notifications

    n = delete_notifications(current_user)
    db.session.commit()
    return {"ok": True, "deleted": n}


# ================================================================ Profile

@bp.route("/profile")
def profile():
    from app.utils.timezones import choices, name_for

    me = current_user._get_current_object()
    return {"timezone": me.timezone or "", "zone_now": name_for(me), "zones": [{"name": n, "label": label} for n, label in choices()],
            "business_zone": me.business.timezone or "Africa/Kigali", "photo": bool(me.photo_version)}


# ================================================================ Notes for one page ("How this works")

@bp.route("/guide/<section>")
def guide(section):
    """One section of the website's Notes (Finance → How this works …), in the app's language (?lang=fr). The
    formulas come as HTML drawn on the server (app/utils/mathfmt.py escapes everything else)."""
    from app.routes.business.notes.guide import GUIDE
    from app.utils.i18n import translate
    from app.utils.mathfmt import math

    found = next((s for s in GUIDE if s["id"] == section), None)
    if found is None:
        return error(404, "not_found", "There are no notes on that.")
    lang = (request.args.get("lang") or "en")[:5]

    def tr(text):
        return translate(text, lang) if text else ""

    return {"id": found["id"], "title": tr(found["title"]), "intro": tr(found.get("intro", "")),
            "terms": [{"id": t["id"], "term": tr(t["term"]), "text": tr(t.get("text", "")),
                       "formula": [str(math(f)) for f in t.get("formula") or []],
                       "where": [{"symbol": str(math(sym)), "meaning": tr(meaning)} for sym, meaning in t.get("where") or []],
                       "example": tr(t.get("example", ""))}
                      for t in found.get("terms", []) if not t.get("tree")]}
