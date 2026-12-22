"""The desktop app's History, "Chat about this", Customers and AI suggests, from the website's own code.

    GET  /api/v1/history/order/<ref> | purchase/<id> | product/<ref>
    GET  /api/v1/chat/people          POST /api/v1/chat/share {"to", "body", "about", "link"}
    GET  /api/v1/partners?q=
    GET  /api/v1/insights             GET /api/v1/insights/full
"""
from flask import request
from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models import Role
from app.routes.api import bp, error
from app.utils.i18n import translate
from app.utils.money import major_number
from app.utils.tenant import scoped


def _need(role, what):
    if not current_user.has_role(role):
        return error(403, "forbidden", f"{what} is not part of your role.")
    return None


# ================================================================ History

def _entries(entries):
    """The website's History list (app/utils/history.py), worded in the person's language."""
    return {"entries": [{"text": translate(e["text"], **(e.get("args") or {})), "no": (e.get("args") or {}).get("no") or "",
                         "note": e.get("note") or "", "who": e.get("who") or "",
                         "at": e["local"].strftime("%Y-%m-%dT%H:%M") if e.get("local") else None,
                         "lines": [[str(label), str(old), str(new)] for label, old, new in (e.get("lines") or [])]}
                        for e in entries]}


@bp.route("/history/order/<ref>")
def history_order(ref):
    from app.utils import history
    from app.utils.refs import sale_or_404

    stop = _need(Role.STAFF, "Orders")
    return stop or _entries(history.order_history(sale_or_404(ref)))


@bp.route("/history/purchase/<int:movement_id>")
def history_purchase(movement_id):
    from app.routes.business.stock.routes import _purchase_or_404
    from app.utils import history

    stop = _need(Role.STAFF, "Stock")
    return stop or _entries(history.purchase_history(_purchase_or_404(movement_id)))


@bp.route("/history/product/<ref>")
def history_product(ref):
    from app.utils import history
    from app.utils.refs import product_or_404

    stop = _need(Role.STAFF, "Stock")
    return stop or _entries(history.product_history(product_or_404(ref)))


# ================================================================ Chat about this

@bp.route("/chat/people")
def chat_people():
    """Who a line can be sent to: the website's own list (messages/people)."""
    from app.routes.business.messages.routes import ROLE, people_list

    stop = _need(ROLE, "Messages")
    return stop or people_list()


@bp.route("/chat/share", methods=["POST"])
def chat_share():
    """One message to each person chosen, with what it is about and a link back to it — the website's messages/share
    (the link is a page of the website, e.g. /onetransport/sales/?q=S-INV-12; the app opens it as its own page)."""
    from app.routes.business.messages.routes import ROLE, share

    stop = _need(ROLE, "Messages")
    return stop or share()


# ================================================================ Customers (the code's "partners")

@bp.route("/partners")
def partners():
    """The Customers page: the known customers, their orders and what they owe. Staff look (they pick them in an
    order); managers and administrators add and change them, administrators remove them (partners/…, through /web)."""
    from app.models import Partner, Sale
    from app.routes.business.sales.orders import owed_by_all

    stop = _need(Role.STAFF, "Customers")
    if stop:
        return stop
    q = (request.args.get("q") or "").strip()[:80]
    rows, close = scoped(Partner).order_by(func.lower(Partner.name)), False
    if q:                                  # (the website's: every word, in any order; nothing exact: typos forgiven)
        from app.utils.search import search
        found, close = search(rows, q, Partner.name, Partner.phone, Partner.email, Partner.address)
    else:
        found = rows.all()
    orders = {pid: (n, last) for pid, n, last in
              db.session.query(Sale.partner_id, func.count(Sale.id), func.max(Sale.sold_on))
              .filter(Sale.business_id == current_user.business_id, Sale.partner_id.isnot(None))
              .group_by(Sale.partner_id).all()}
    owes, cur = owed_by_all(current_user.business_id), current_user.business.currency
    listed = []
    for pt in found:
        n, last = orders.get(pt.id, (0, None))
        listed.append({"id": pt.id, "name": pt.name, "phone": pt.phone or "", "email": pt.email or "",
                       "address": pt.address or "", "note": pt.note or "", "orders": n,
                       "last_order": last.isoformat() if last else None, "owes": major_number(owes.get(pt.id, 0), cur)})
    return {"partners": listed, "total": scoped(Partner).count(), "q": q, "close_match": close,
            "owed": major_number(sum(owes.values()), cur),
            "currency": cur,
            "can_edit": current_user.has_role(Role.MANAGER), "can_remove": current_user.has_role(Role.ADMIN)}


# ================================================================ AI suggests

@bp.route("/insights")
def insights():
    """AI suggests, as the website's page: {"state": "off"} (with the price), {"state": "terms"} (an administrator
    agrees first) or {"state": "on", "page": …} — the cards' words are HTML with only <b> inside (wording.fill)."""
    from app.insights import service
    from app.routes.platform.subscriptions import fee_currency
    from app.utils import features

    stop = _need(Role.MANAGER, "AI suggests")
    if stop:
        return stop
    business = current_user.business
    state = features.state(business.company, "ai")
    cur = business.currency
    base = {"admin": current_user.has_role(Role.ADMIN), "currency": cur,
            "fee": major_number(state["fee"], fee_currency()) if state.get("fee") else None, "fee_currency": fee_currency(),
            "days_left": state.get("days_left"), "until": state["until"].isoformat() if state.get("until") else None,
            "branch": business.branch_name or business.name}
    if not state["on"]:
        return dict(base, state="off")
    if not service.business_agreed(business):
        return dict(base, state="terms")
    p = service.business_page(current_user)
    page = {"level": p["level"], "summary": str(p["summary"] or ""), "window_days": p.get("window_days") or 0,
            "tiles": [{"label": translate(t["label"]), "value": str(t["value"]), "span": t.get("span")} for t in p["tiles"]],
            "cards": [{"id": c["id"], "kind": c["kind"], "level": c["level"], "title": str(c["title"]), "text": str(c["text"]),
                       "how": [[str(f), str(m)] for f, m in (c.get("how") or [])]} for c in p["cards"]],
            "restock": [{"sku": sku, "name": name, "lead": lead} for sku, name, lead in (p.get("restock") or [])],
            "ai_words": bool(p.get("ai_words"))}
    return dict(base, state="on", page=page)


@bp.route("/insights/full")
def insights_full():
    """View full analysis: every number behind the suggestions, worked out now (never saved: the website opens it
    at a new random address each time; the app shows it in its own window)."""
    from app.insights import service

    stop = _need(Role.MANAGER, "AI suggests")
    if stop:
        return stop
    if not (service.business_has_access(current_user) and service.business_agreed(current_user.business)):
        return error(403, "not_on", "AI suggests is off, or its terms aren't agreed yet.")
    return {"full": _plain(service.business_full(current_user))}


def _plain(value):
    """The full analysis as JSON: dates as "2026-12-14", everything else as it is."""
    from datetime import date, datetime

    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)
