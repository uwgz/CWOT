"""Surveys, audits and Settings for the desktop app; changes go through the website's forms (bridge.py).

    GET /api/v1/surveys            GET /api/v1/surveys/builder[/<code>]    GET /api/v1/surveys/<code>
    GET /api/v1/audits             GET /api/v1/audits/new                  GET /api/v1/audits/<code>
    GET /api/v1/settings
"""
from flask import request, url_for
from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models import Role, Survey, SurveyResponse
from app.utils import offline_lock
from app.models.mixins import as_utc
from app.routes.api import bp, error
from app.routes.api.pages import _need
from app.utils.tenant import scoped


def _desktop(business):
    """Settings → Desktop app (administrators): one code per computer, given to one person each."""
    from app.utils import desktop_seats

    if not (business.desktop_seats or business.desktop_on):
        return None
    d = desktop_seats.summary(business)
    return {"count": d["count"], "left": d["left"], "on": business.desktop_on,
            "next": {"id": d["next"].id, "last4": d["next"].last4} if d["next"] else None,
            "people": [{"username": u.username, "name": u.full_name, "role": u.role} for u in d["people"]],
            "given": [{"last4": c.last4, "name": c.user.full_name, "role": c.user.role,
                       "at": as_utc(c.shared_at).isoformat() if c.shared_at else None} for c in d["given"]]}


def _features(business):
    from app.routes.platform.subscriptions import fee_currency
    from app.utils import features
    from app.utils.money import price

    cur = fee_currency()
    return [{"key": f["key"], "name": f["name"], "what": f["what"], "on": f["on"], "blocked": f["blocked"],
             "until": f["until"].isoformat() if f["until"] else None, "ended": f["ended"].isoformat() if f["ended"] else None,
             "free_now": f["free_now"], "free_left": f["free_left"], "price": price(f["fee"], cur, True) if cur and f["fee"] else "",   # "": not set yet
             "needs": f["needs_name"]} for f in features.states(business)]


def _iso(dt):
    return as_utc(dt).isoformat() if dt else None


# ================================================================ Surveys

def _survey(code):
    return scoped(Survey).filter(Survey.token == (code or "").lower()).first()


@bp.route("/surveys")
def surveys_page():
    from app.routes.business.surveys.routes import ROLE, public_link

    stop = _need(ROLE, "Surveys")
    if stop:
        return stop
    surveys = scoped(Survey).order_by(Survey.created_at.desc()).all()
    counts = dict(db.session.query(SurveyResponse.survey_id, func.count(SurveyResponse.id))
                  .filter(SurveyResponse.business_id == current_user.business_id)
                  .group_by(SurveyResponse.survey_id).all())
    from app.routes.business.surveys.services import steps

    return {"audits": current_user.has_role(Role.ADMIN), "surveys": [{"code": s.token, "title": s.title, "intro": s.intro or "", "open": bool(s.is_open),
                         "questions": len(s.questions or []), "answers": counts.get(s.id, 0), "link": public_link(s),
                         "by": s.created_by_name or "", "created_at": _iso(s.created_at),
                         "draft": bool(s.draft), "steps": steps(s) if s.draft else []} for s in surveys]}


@bp.route("/surveys/builder")
@bp.route("/surveys/builder/<code>")
def survey_builder(code=None):
    from app.models.business.survey import COLUMN_KINDS, DEFAULT_UNITS, QUESTION_KINDS
    from app.routes.business.surveys.routes import EXAMPLE, ROLE
    from app.routes.business.surveys.services import MAX_COLUMNS, MAX_QUESTIONS

    stop = _need(ROLE, "Surveys")
    if stop:
        return stop
    survey = None
    if code:
        survey = _survey(code)
        if survey is None:
            return error(404, "not_found", "This survey isn't there any more.")
    return {"code": survey.token if survey else None, "title": survey.title if survey else "",
            "intro": (survey.intro or "") if survey else "", "questions": survey.questions if survey else EXAMPLE,
            "answered": bool(survey and survey.responses),
            "kinds": [{"key": k, "label": v} for k, v in QUESTION_KINDS.items()],
            "column_kinds": [{"key": k, "label": v} for k, v in COLUMN_KINDS.items()],
            "default_units": DEFAULT_UNITS, "max_questions": MAX_QUESTIONS, "max_columns": MAX_COLUMNS}


def _clean(value):
    """Numbers as numbers (no 1.0), everything else as it is: for JSON."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


@bp.route("/surveys/<code>")
def survey_results(code):
    from app.routes.business.surveys.routes import ROLE, public_link
    from app.routes.business.surveys.services import summary

    stop = _need(ROLE, "Surveys")
    if stop:
        return stop
    survey = _survey(code)
    if survey is None:
        return error(404, "not_found", "This survey isn't there any more.")
    responses = SurveyResponse.query.filter_by(survey_id=survey.id).order_by(SurveyResponse.id).all()
    items = []
    for item in summary(survey, responses):
        q = item["q"]
        out = {"id": q["id"], "kind": q["kind"], "label": q["label"], "answered": item["answered"]}
        if "latest" in item:
            out["latest"] = [{"at": _iso(at), "text": text} for at, text in item["latest"]]
        if "stats" in item:
            out["stats"] = {k: _clean(v) for k, v in item["stats"].items()} if item["stats"] else None
        if "options" in item:
            out["options"] = item["options"]
        if q["kind"] == "list":
            out.update({"rows": item["rows"], "key_label": item["key_label"], "unit_label": item["unit_label"],
                        "number_cols": [c["label"] for c in item["number_cols"]],
                        "groups": [{"name": g["name"], "unit": g["unit"], "count": g["count"],
                                    "stats": [{k: _clean(v) for k, v in st.items()} if st else None for st in g["stats"]]}
                                   for g in item["groups"][:300]],
                        "more_groups": max(0, len(item["groups"]) - 300)})
        items.append(out)
    shown = (survey.questions or [])[:3]
    recent = list(reversed(responses))[:50]
    return {"code": survey.token, "title": survey.title, "intro": survey.intro or "", "open": bool(survey.is_open),
            "link": public_link(survey), "by": survey.created_by_name or "", "questions": survey.questions or [],
            "answers": len(responses), "last_at": _iso(responses[-1].created_at) if responses else None,
            "summary": items, "columns": [{"id": q["id"], "kind": q["kind"], "label": q["label"]} for q in shown],
            "recent": [{"id": r.id, "number": len(responses) - i, "at": _iso(r.created_at),
                        "answers": {q["id"]: _clean(r.answers.get(q["id"])) for q in shown}} for i, r in enumerate(recent)]}


# ================================================================ Audits (Surveys → Audits)

def _audit(code):
    from app.models import BusinessAudit

    return scoped(BusinessAudit).filter(BusinessAudit.token == (code or "").lower()).first()


def _audit_status(a):
    if a.status == "submitted":
        return "done" if a.reviewed_at else "review"
    return a.status                                        # draft | open | closed


@bp.route("/audits")
def audits_page():
    from app.models import BusinessAudit
    from app.routes.business.audits import services as svc
    from app.routes.business.audits.routes import ROLE

    stop = _need(ROLE, "Audits")
    if stop:
        return stop
    out = []
    for a in scoped(BusinessAudit).order_by(BusinessAudit.created_at.desc()).all():
        done, total = svc.progress(a)
        row = {"code": a.token, "title": a.title, "created_at": _iso(a.created_at),
               "auditor": a.auditor_name or "", "assigned": a.assigned_name or "", "picked": a.is_taken,
               "status": _audit_status(a), "done": done, "total": total}
        if a.status == "draft":                            # its steps, and what the step pop-ups are filled with
            d = svc.draft_of(a)
            row["draft"] = {"note": a.note or "", "assigned": str(a.assigned_id or "later"), "sections": a.sections or [],
                            "locations": d.get("locations", []), "blind": bool(a.blind),
                            "checklist": d.get("checklist", ""), "steps": svc.steps(a)}
        out.append(row)
    return {"audits": out}


@bp.route("/audits/new")
def audit_new_page():
    from app.models.business.business_audit import DEFAULT_CHECKLIST, SECTIONS
    from app.routes.business.audits import services as svc
    from app.routes.business.audits.routes import ROLE
    from app.routes.business.stock.locations import location_summary, sync_business
    from app.utils.i18n import translate

    stop = _need(ROLE, "Audits")
    if stop:
        return stop
    sync_business(current_user.business_id)
    locations = [{"id": loc.id, "name": loc.name, "products": n}
                 for loc, n, q in location_summary(current_user.business_id) if q > 0]
    db.session.commit()
    return {"sections": [{"key": k, "label": v} for k, v in SECTIONS.items()], "locations": locations,
            "checklist": "\n".join(translate(q) for q in DEFAULT_CHECKLIST),
            "auditors": [{"id": u.id, "name": u.full_name} for u in svc.auditors(current_user.business_id)]}


@bp.route("/audits/<code>")
def audit_page(code):
    from app.models import ProductLocation
    from app.routes.business.audits import services as svc
    from app.routes.business.audits.routes import ROLE
    from app.utils.tenant import for_business

    stop = _need(ROLE, "Audits")
    if stop:
        return stop
    a = _audit(code)
    if a is None:
        return error(404, "not_found", "This audit isn't there any more.")
    done, total = svc.progress(a)
    applied = svc.applied_lines(a)
    now = {}
    if applied:
        now = {(pl.product_id, pl.location_id): pl.quantity for pl in for_business(ProductLocation, a.business_id)}
    res = svc.results(a)
    if "stock" in res:
        for r in res["stock"]["rows"]:
            r["corrected"] = r["id"] in applied
            r["now"] = now.get((r.get("product_id"), r.get("location_id")), 0) if applied else None
    return {"code": a.token, "title": a.title, "note": a.note or "", "status": a.status, "blind": bool(a.blind),
            "by": a.created_by_name or "", "created_at": _iso(a.created_at), "started_at": _iso(a.started_at),
            "saved_at": _iso(a.saved_at), "submitted_at": _iso(a.submitted_at), "applied_at": _iso(a.applied_at), "reviewed_at": _iso(a.reviewed_at),
            "applied_by": a.applied_by_name or "", "auditor": a.auditor_name or "", "auditor_detail": a.auditor_detail or "",
            "signed": a.status == "submitted" and bool(a.signature),
            # no link or access code: the job is given to one auditor, who signs in on the website and picks it
            "assigned": a.assigned_name or "", "assigned_id": a.assigned_id, "picked": a.is_taken,
            "auditors": [{"id": u.id, "name": u.full_name} for u in svc.auditors(a.business_id)],
            "done": done, "total": total, "applied": len(applied), "locations": (a.expected or {}).get("locations") or [],
            "currency": current_user.business.currency, "results": res,
            "photos": [{"code": p.code, "target": p.target, "caption": p.caption or ""} for p in a.photos]}


# ================================================================ Settings

def _receipts(company):
    """Settings → Receipts and tax (the company's, for all its branches): country, registered for tax, the line at the
    bottom of receipts, and the tax rates (app/utils/taxes.py)."""
    from app.models import TaxRate
    from app.utils import taxes
    from app.utils.tenant import for_business

    rates = for_business(TaxRate, company.id).order_by(TaxRate.position, TaxRate.id).all()
    return {"country": company.country or "", "vat_registered": bool(company.vat_registered),
            "tax_added": bool(company.tax_added),
            "added_countries": [k for k in taxes.COUNTRIES if taxes.added_by_default(k)],
            "footer": company.receipt_footer or "",
            "countries": [{"key": k, "label": v} for k, v in taxes.country_choices()],
            "rates": [{"id": r.id, "code": r.code or "", "name": r.name, "label": r.label,
                       "rate": "" if r.rate_bp is None else r.rate[:-1], "default": bool(r.is_default)} for r in rates],
            **_product_types(company)}


def _product_types(company):
    """Settings → Receipts and tax → Product types: every product has one; exempt ones sell without VAT."""
    from app.routes.business.settings.routes import tax_context

    ctx = tax_context(company)
    return {"types": [{"id": t.id, "name": t.name, "exempt": bool(t.tax_exempt), "note": t.note or "",
                       "products": ctx["type_counts"].get(t.id, 0)} for t in ctx["product_types"]],
            "untyped": ctx["untyped_products"], "starter": len(ctx["starter_types"])}


@bp.route("/settings")
def settings_page():
    from app.routes.business.media import SHARE_DEFAULT, business_share
    from app.routes.business.settings.forms import currency_choices
    from app.routes.business.settings.routes import CURRENCY_ROLE, EDIT_ROLE, SHARE_MAX
    from app.utils import owners
    from app.utils.colors import DEFAULTS, SUGGESTED, SUGGESTED_EXTRA
    from app.utils.timezones import choices, name_for

    stop = _need(EDIT_ROLE, "Settings")
    if stop:
        return stop
    b = current_user.business
    admin = current_user.has_role(CURRENCY_ROLE)
    share = business_share(b)
    out = {
        "admin": admin,
        "name": b.name, "username": b.username, "since": _iso(b.created_at),
        "pages": f"{request.host}/{b.username}/",
        "logo": bool(b.logo_version),
        "logo_url": url_for("media.logo", username=b.username, v=b.logo_version, _external=True) if b.logo_version else None,
        "details": {"contact_phone": b.contact_phone or "", "contact_email": b.contact_email or "",
                    "contact_address": b.contact_address or "", "tax_id": b.tax_id or ""},
        "share": {"text": b.share_text or "", "shown": share["text"], "default": SHARE_DEFAULT.format(name=b.name),
                  "max": SHARE_MAX, "address": f"{request.host}/{b.username}", "image": share["image"]},
        "colors": {"bar": b.bar_color, "primary": b.color_primary, "second": b.color_second, "third": b.color_third},
        "color_defaults": DEFAULTS, "dark_suggested": SUGGESTED, "any_suggested": SUGGESTED_EXTRA,
        "timezone": name_for(current_user), "timezone_set": bool(b.timezone), "zones": [{"name": n, "label": label} for n, label in choices()],
        "clock_in_required": bool(b.clock_in_required),
        "manufacturing": bool(b.company.manufacturing),             # Settings → Manufacturing (the company's)
        "known_customers": _known_customers(b),                    # Settings → Known customers (the company's)
        "currency": {"code": b.currency, "name": b.currency_name, "locked": bool(b.currency_locked),
                     "confirmed_at": _iso(b.currency_confirmed_at),
                     "choices": [{"key": k, "label": v} for k, v in currency_choices()]},
        "owners": None,
        # offline (app/utils/offline_lock.py): mode = the platform allows it, enabled = turned on, people = who may
        # paid features (app/utils/features.py): Desktop app, Offline work
        "features": _features(b),
        "desktop": _desktop(b) if admin else None,
        "offline": {
            # (still shown while someone is offline after the feature switched off: their work may come back)
            "mode": bool(b.offline_mode or offline_lock.active_session(b.id)),
            "enabled": bool(b.offline_mode and b.offline_enabled),
            "lock": {k: v for k, v in (offline_lock.lock_info(current_user) or {}).items() if k != "since_at"} or None,
            "people": ([{"ref": emp.ref, "name": u.full_name, "role": u.role, "allowed": bool(u.can_work_offline)}
                        for u, emp in offline_lock.people(b.id)] if (b.offline_mode or offline_lock.active_session(b.id)) and admin else []),
        },
    }
    if admin:
        out["receipts"] = _receipts(b.company)
    if current_user.has_role(Role.ADMIN) and not b.is_branch:
        from app.utils import branches as _branches

        company = b.company
        out["branches"] = {"limit": _branches.limit(company), "can_add": _branches.can_add(company),
                           "list": [{"key": x.branch_key, "name": x.branch_label, "main": x.id == company.id,
                                     "address": x.contact_address or "", "phone": x.contact_phone or ""}
                                    for x in _branches.every(company)]}
    if current_user.has_role(Role.ADMIN):
        out["owners"] = [{"code": link.code, "name": link.person_name, "email": link.person_email or "", "status": link.status,
                          "personal": link.has_personal,
                          "asked_at": _iso(link.asked_at), "decided_at": _iso(link.decided_at)}
                         for link in owners.links_of_business(b.id)]
        out["owner_team"] = [{"id": e.id, "name": e.full_name, "job": e.job_title} for e in owners.team_choices(b.id)]
        added = {link.employee_id for link in owners.links_of_business(b.id) if link.is_active and not link.has_personal}
        out["owner_link_team"] = [{"id": e.id, "name": e.full_name, "job": e.job_title, "owner": e.id in added}
                                  for e in owners.link_choices(b.id)]
    return out


def _known_customers(business):
    from app.routes.business.sales.orders import credit_terms
    from app.utils.money import major_number

    share, most = credit_terms(business)
    return {"share": share, "most": major_number(most, business.currency)}

