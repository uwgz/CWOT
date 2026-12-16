"""Documents and Notes for the desktop app; changes and files go through the bridge (app/routes/api/bridge.py).

    GET /api/v1/documents
    GET /api/v1/notes?lang=fr
"""
from flask import request
from flask_login import current_user

from app.models import Role
from app.models.mixins import as_utc
from app.routes.api import bp


def _iso(dt):
    return as_utc(dt).isoformat() if dt else None


@bp.route("/documents")
def documents_page():
    from app.models.business.document import VISIBILITY
    from app.routes.business.documents import payments
    from app.routes.business.documents.routes import UPLOAD_ROLE
    from app.routes.business.documents.services import (ACCEPT, MAX_BYTES, OPENS_IN_BROWSER, can_change,
                                                        employee_choices, visibility_choices, visible_documents)

    me = current_user._get_current_object()
    docs = visible_documents(me)
    can_upload = me.has_role(UPLOAD_ROLE)
    people = employee_choices(me) if can_upload else []
    pay = payments.page_context(me)
    return {
        "business": me.business.name, "admin": me.has_role(Role.ADMIN), "can_upload": can_upload,
        "documents": [{"id": d.id, "title": d.title, "note": d.note or "", "filename": d.filename, "size": d.size,
                       "mime": d.mime, "kind": d.kind, "visibility": d.visibility, "visibility_label": d.visibility_label,
                       "employee_id": d.employee_id, "employee": d.employee.full_name if d.employee else "",
                       "uploaded_by": d.uploaded_by_name or "", "created_at": _iso(d.created_at),
                       "opens": d.mime in OPENS_IN_BROWSER, "can_change": can_change(me, d)} for d in docs],
        "counts": {v: sum(1 for d in docs if d.visibility == v) for v in VISIBILITY},
        "choices": [{"key": v, "label": label, "hint": hint} for v, label, hint in visibility_choices(me)],
        "people": [{"id": e.id, "name": e.full_name, "job": e.job_title or "",
                    "role": e.user.role_label if e.user else "No sign-in (counts as Staff)"} for e in people],
        "accept": ACCEPT, "max_mb": MAX_BYTES // 1_000_000,
        "payments": {"details": [{**d, "added": _iso(d["added"])} for d in pay["pay_details"]],
                     "owners": [{"key": k, "name": n} for k, n in pay["pay_owners"]],
                     "kinds": pay["pay_kinds"]},
    }


def _tree(node, tr, math):
    return {"f": str(math(node["f"])), "say": tr(node["say"]), "mark": node["mark"],
            "kids": [_tree(k, tr, math) for k in node["kids"]]}


@bp.route("/notes")
def notes_page():
    from app.routes.api.pages import _capacity_details, _mj
    from app.routes.business.notes.guide import GUIDE
    from app.routes.business.notes.trees import MARKS, TREE_TITLES
    from app.utils import quotes
    from app.utils.i18n import translate
    from app.utils.mathfmt import math

    lang = (request.args.get("lang") or "en")[:5]

    def tr(text):
        return translate(text, lang) if text else ""

    sections = []
    for s in GUIDE:
        terms = []
        for t in s.get("terms", []):
            item = {"id": t["id"], "term": tr(t["term"]), "text": tr(t.get("text", "")),
                    "formula": [str(math(f)) for f in t.get("formula") or []],
                    "where": [{"symbol": str(math(sym)), "meaning": tr(meaning)} for sym, meaning in t.get("where") or []],
                    "example": tr(t.get("example", "")), "tree": None}
            if t.get("tree"):
                tree = t["tree"]
                item["tree"] = {"root": _tree(tree["root"], tr, math), "after": [str(math(f)) for f in tree.get("after") or []]}
            terms.append(item)
        sections.append({"id": s["id"], "title": tr(s["title"]), "icon": s.get("icon", "note"), "intro": tr(s.get("intro", "")),
                         "terms": terms})

    owner = {"business_id": current_user.business_id}
    q = quotes.for_business(current_user.business_id)
    out = {
        "sections": sections,
        "marks": {k: {"sign": sign, "text": tr(text)} for k, (sign, text) in MARKS.items()},
        "tree_titles": {k: tr(v) for k, v in TREE_TITLES.items()},
        "quote": {"text": q.get("text", ""), "author": q.get("author") or ""} if q else None,
        "quotes": [{"id": x.id, "text": x.text, "author": x.author or "", "by": x.created_by_name or "",
                    "at": _iso(x.created_at)} for x in quotes.own_list(owner)],
        "max_quotes": quotes.MAX_OWN, "can_edit_quotes": current_user.has_role(Role.MANAGER),
        "capacity": None, "currency": current_user.business.currency,
    }
    if current_user.has_role(Role.ADMIN):
        from app.routes.business.finance.capacity import loss_capacity

        cap = loss_capacity(current_user.business_id)
        out["capacity"] = {"configured": cap["configured"], "status": cap.get("status"),
                           "cash": _mj(cap.get("cash")) if cap["configured"] else None,
                           "affordable": _mj(cap.get("affordable")) if cap["configured"] else None,
                           "burn": _mj(cap["burn"]), "runway_months": cap.get("runway_months"),
                           "used_pct": cap.get("used_pct"), "window_label": cap["window_label"], **_capacity_details(cap)}
    return out
