"""Messages: /messages/ and /messages/<code> (the code hides database ids). An open conversation checks every 25
seconds; elsewhere the unread count comes with each page."""
from flask import Response, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Role
from app.routes.business.messages import bp
from app.routes.business.messages.services import (MessageError, conversations, delete_message, deleted_since,
                                                   find_in_thread, mark_read, peer_code, peer_of, readers, send,
                                                   thread, unread_count)
from app.models.business.message import (CHAT_BG, CHAT_MINE, CHAT_THEIRS, DELETE_MINUTES, EVERYONE, MESSAGE_MAX,
                                         chat_style)
from app.utils.i18n import translate
from app.utils.permissions import require_role

ROLE = Role.VIEW_ONLY
POLL_SECONDS = 25


def _forget_counts():
    """The numbers on the top bar are kept a few seconds (app/__init__.py): count again on the next page."""
    cache = current_app.extensions.get("cw_shell_cache")
    if cache is not None:
        cache.pop(("business", current_user.id), None)


@bp.route("/")
@require_role(ROLE)
def index():
    return render_template("business/messages/index.html", page_title="Messages", page_detail="",
                           convos=conversations(current_user), peer=None, other=None, rows=[])


@bp.route("/<peer>")
@require_role(ROLE)
def conversation(peer):
    peer_id, other = peer_of(current_user, peer)
    if peer_id is None:
        abort(404)
    rows = thread(current_user, peer_id)
    if rows:
        mark_read(current_user, peer_id, rows[-1].id)
        db.session.commit()
        _forget_counts()
    title = "Everyone" if peer_id == EVERYONE else other.full_name
    return render_template("business/messages/index.html", page_title="Messages", page_detail=title,
                           convos=conversations(current_user), peer=peer_id, other=other, rows=rows, title=title,
                           code=peer_code(current_user.business_id, peer_id),
                           most=MESSAGE_MAX, poll=POLL_SECONDS, chat_css=chat_style(current_user.business),
                           reads=readers(current_user, peer_id),
                           chat_photo=_photo_url(current_user.business),
                           can_color=current_user.has_role(Role.ADMIN), mine_colors=CHAT_MINE, theirs_colors=CHAT_THEIRS,
                           bg_colors=CHAT_BG, delete_minutes=DELETE_MINUTES)


@bp.route("/<peer>", methods=["POST"])
@require_role(ROLE)
def post(peer):
    peer_id, other = peer_of(current_user, peer)
    if peer_id is None:
        abort(404)
    fetch = request.headers.get("X-Requested-With") == "fetch"
    try:
        msg = send(current_user, peer_id, request.form.get("body"), reply_to=request.form.get("reply_to"))
    except MessageError as e:
        if fetch:
            return jsonify(ok=False, error=translate(str(e))), 422
        flash(str(e), "error")
        return redirect(url_for("messages.conversation", peer=peer))
    db.session.commit()
    if fetch:
        return jsonify(ok=True, html=render_template("business/messages/_bubbles.html", rows=[msg], peer=peer_id, reads=[],
                                                       admin=current_user.has_role(Role.ADMIN)),
                       last=msg.id)
    return redirect(url_for("messages.conversation", peer=peer))


@bp.route("/<peer>/new")
@require_role(ROLE)
def newer(peer):
    """What arrived after ?after=<id> (the open conversation asks this every 25 seconds while on screen)."""
    peer_id, other = peer_of(current_user, peer)
    if peer_id is None:
        abort(404)
    after = request.args.get("after", 0, type=int)
    rows = thread(current_user, peer_id, after=after)          # (after=0: an empty conversation's first messages)
    if rows:
        mark_read(current_user, peer_id, rows[-1].id)
        db.session.commit()
        _forget_counts()
    reads = readers(current_user, peer_id)
    admin = current_user.has_role(Role.ADMIN)
    return jsonify(html=render_template("business/messages/_bubbles.html", rows=rows, peer=peer_id, reads=reads,
                                        admin=admin) if rows else "",
                   reads=reads, deleted=deleted_since(current_user, peer_id, request.args.get("first", 0, type=int)),
                   last=rows[-1].id if rows else after, unread=unread_count(current_user))


@bp.route("/<peer>/delete", methods=["POST"])
@require_role(ROLE)
def delete(peer):
    """Delete one message (form: id): your own in the first 30 minutes; administrators any message, any time."""
    peer_id, other = peer_of(current_user, peer)
    if peer_id is None:
        abort(404)
    msg = find_in_thread(current_user, peer_id, request.form.get("id"))
    if msg is None:
        abort(404)
    try:
        delete_message(current_user, msg, current_user.has_role(Role.ADMIN))
    except MessageError as e:
        return jsonify(ok=False, error=translate(str(e))), 422
    db.session.commit()
    _forget_counts()
    return jsonify(ok=True, id=msg.id)


@bp.route("/people")
@require_role(ROLE)
def people_list():
    """⋮ › Chat: who the message can go to — Everyone, then each person (name and role)."""
    from app.routes.business.messages.services import people

    biz = current_user.business_id
    return jsonify(people=[{"code": peer_code(biz, EVERYONE), "name": translate("Everyone"), "everyone": True}]
                   + [{"code": peer_code(biz, u.id), "name": u.full_name, "role": translate(Role.LABELS.get(u.role, u.role))} for u in people(current_user)])


@bp.route("/share", methods=["POST"])
@require_role(ROLE)
def share():
    """⋮ › Chat on any line: one message to each person (or Everyone) chosen, with what it is about and a link back to
    it. {"to": [codes], "body": "…", "about": "Order S-INV-12, One Transport LTD", "link": "/kigaliretail/sales/?q=…"}"""
    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").strip()
    about = " ".join(str(data.get("about") or "").split())[:200]
    link = str(data.get("link") or "")
    if not link.startswith("/") or link.startswith("//"):          # only a page of this site
        link = ""
    peers = []
    for code in data.get("to") or []:
        peer_id, _ = peer_of(current_user, str(code))
        if peer_id is not None and peer_id not in peers and peer_id != current_user.id:
            peers.append(peer_id)
    if not peers:
        return jsonify(ok=False, error=translate("Choose who gets it.")), 422
    if not body:
        return jsonify(ok=False, error=translate("Write a message first.")), 422
    text = body
    if link:                    # "↪ what it is" and the link on the last two lines: shown as a coloured card (linkify)
        text += f"\n\n{REF_MARK} {about or translate('Open')}\n" + request.host_url.rstrip("/") + link
    try:
        for peer_id in peers:
            send(current_user, peer_id, text)
    except MessageError as e:
        db.session.rollback()
        return jsonify(ok=False, error=translate(str(e))), 422
    db.session.commit()
    return jsonify(ok=True, sent=len(peers), message=translate("Sent."),
                   open=url_for("messages.conversation", peer=peer_code(current_user.business_id, peers[0])))


@bp.route("/count")
@require_role(ROLE)
def count():
    """The unread number, for the floating button on phones (asked every few minutes while the app is on screen)."""
    return jsonify(unread=unread_count(current_user))


@bp.route("/color", methods=["POST"])
@require_role(Role.ADMIN)
def color():
    """The business's chat colours (administrators): what = mine | theirs | bg, value = one of the choices or ""."""
    what, value = request.form.get("what"), (request.form.get("value") or "").lower()
    choices = {"mine": CHAT_MINE, "theirs": CHAT_THEIRS, "bg": CHAT_BG}.get(what)
    if choices is None:
        abort(400)
    setattr(current_user.business, f"chat_{what}", value if value in choices else None)   # else: the default
    db.session.commit()
    return jsonify(ok=True, style=chat_style(current_user.business))


@bp.route("/background.jpg")
@require_role(ROLE)
def background():
    """The photo behind the messages (an administrator chose it). ?v= changes with each new photo."""
    data = current_user.business.chat_photo if current_user.business.chat_photo_version else None
    if not data:
        abort(404)
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@bp.route("/background", methods=["POST"])
@require_role(Role.ADMIN)
def set_background():
    """Administrators: a photo behind the messages for everyone (made smaller first), or remove=1 to take it away."""
    from app.utils.images import ImageError, picture_jpeg

    business = current_user.business
    if request.form.get("remove"):
        business.chat_photo, business.chat_photo_version = None, None
    else:
        try:
            business.chat_photo = picture_jpeg(request.files.get("photo"), size=1600)
        except ImageError as e:
            return jsonify(ok=False, error=translate(str(e))), 422
        business.chat_photo_version = (business.chat_photo_version or 0) + 1
    db.session.commit()
    return jsonify(ok=True, url=_photo_url(business))


def _photo_url(business):
    return url_for("messages.background", v=business.chat_photo_version) if business.chat_photo_version else ""


_URL = None


REF_MARK = "↪"


def _reference(text):
    """(the message without it, what it is about, the link) when the message ends with a reference to a line of this
    site (⋮ › Chat), else (text, None, None)."""
    import re

    m = re.search(r"\n\n" + REF_MARK + r" ([^\n]{1,200})\n(https?://[^\s]+)\s*$", text or "")
    host = request.host if request else ""
    if not m or not host or m.group(2).split("/")[2].lower() != host.lower():
        return text, None, None
    return text[:m.start()], m.group(1), m.group(2)


@bp.app_template_filter("linkify")
def linkify(text):
    """With a reference at the end (⋮ › Chat): the message, then a coloured card that opens the line it is about."""
    from markupsafe import Markup

    body, about, link = _reference(text)
    if about is None:
        return _linkify(text)
    card = Markup('<a href="{}" class="cw-ref-link"><span class="cw-ref-k">{}</span><b>{}</b></a>').format(
        link, translate("Open"), about)
    return _linkify(body) + Markup("\n") + card


@bp.app_template_filter("plain_message")
def plain_message(text):
    """A message in one line of words (the conversation list, a quoted message, the reply box): with a reference at
    the end (⋮ › Chat), "↪ what it is about" in place of the link, never the web address."""
    body, about, _link = _reference(text)
    if about is None:
        return text
    return (body.rstrip() + " " if body.strip() else "") + REF_MARK + " " + about


def _linkify(text):
    """A message's text, safe for the page, with web addresses made into links (www.… too).
    Links to CountWell open in the same tab; others in a new one."""
    import re

    from markupsafe import Markup, escape

    global _URL
    if _URL is None:
        _URL = re.compile(r"(https?://[^\s<>\"']+|www\.[^\s<>\"']+)", re.I)
    host = request.host if request else ""
    out, last = [], 0
    for m in _URL.finditer(text or ""):
        url = m.group(0)
        trail = ""
        while url and url[-1] in ".,;:!?)]}'\"":                 # "see https://x.com." → the dot isn't the link
            trail = url[-1] + trail
            url = url[:-1]
        href = url if url.lower().startswith("http") else "https://" + url
        here = host and href.split("/")[2].lower() == host.lower()
        target = "" if here else ' target="_blank" rel="noopener noreferrer"'
        out.append(escape(text[last:m.start()]))
        out.append(Markup(f'<a href="{escape(href)}"{target} class="break-all underline underline-offset-2">{escape(url)}</a>'))
        out.append(escape(trail))
        last = m.end()
    out.append(escape((text or "")[last:]))
    return Markup("").join(out)
