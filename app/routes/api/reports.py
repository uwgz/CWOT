"""Reports for the desktop app: Business reports, Work reports, Trackers and Punch. Forms go through the website
(bridge.py); trackers save their JSON table here, and Punch clocks in and out here.

    GET  /api/v1/reports
    GET  /api/v1/work-reports                 GET /api/v1/work-reports/form/<code>
    GET  /api/v1/work-reports/builder[/<code>] GET /api/v1/work-reports/r/<code>
    GET  /api/v1/trackers                     POST /api/v1/trackers {"title"}
    GET  /api/v1/trackers/<code>              POST /api/v1/trackers/<code> {"data", "title"}   POST …/delete
    GET  /api/v1/punch?days=14&day=2026-12-21 POST /api/v1/punch {"action": "in"|"out"}
    GET  /api/v1/weekly                       GET /api/v1/weekly/<code>     (administrators; actions through bridge.py)
"""

from flask import request
from flask_login import current_user

from app.extensions import db
from app.models import Role, User, WorkReport, WorkReportForm
from app.models.mixins import as_utc
from app.routes.api import bp, error
from app.routes.api.pages import _need
from app.utils.audit import audit
from app.utils.tenant import scoped
from app.utils.timezones import business_today


def _iso(dt):
    return as_utc(dt).isoformat() if dt else None


def _clock(dt):
    """A moment as the person's own clock time (their time zone, like the website): 14:05."""
    from app.utils.ui import local_time

    return local_time(dt) if dt else ""


# ================================================================ Business reports

@bp.route("/reports")
def reports_page():
    from app.routes.business.media import logo_url
    from app.routes.business.reports.exports import allowed_exports
    from app.routes.business.reports.routes import allowed_reports, report_guide
    from app.utils.periods import PERIODS

    stop = _need(Role.MANAGER, "Business reports")
    if stop:
        return stop
    b = current_user.business
    return {"reports": [{"key": k, "title": t, "text": x} for k, t, x in allowed_reports(current_user)],
            "guide": report_guide(current_user),
            "exports": [{"key": k, "title": t, "text": x} for k, t, x in allowed_exports(current_user)],
            "periods": [{"key": k, "label": label} for k, label in PERIODS],
            "admin": current_user.has_role(Role.ADMIN), "today": business_today().isoformat(),
            "has_logo": bool(logo_url(b)), "has_contacts": bool(b.contact_phone or b.contact_email or b.contact_address),
            "business": b.name, "username": b.username, "me": current_user.full_name}


# ================================================================ Work reports

def _form_card(f):
    return {"code": f.code, "title": f.title, "frequency": f.frequency, "frequency_label": f.frequency_label,
            "days_label": f.days_label, "days": list(f.days or []), "everyone": bool(f.everyone),
            "people": len(f.people), "active": bool(f.is_active), "questions": len(f.questions or []),
            "draft": bool(f.draft), "steps": _form_steps(f)}


def _form_steps(f):
    from app.routes.business.workreports.services import steps
    return steps(f)


def _report_card(r):
    return {"code": r.code, "name": r.user_name or "", "user_id": r.user_id, "form": r.form.title,
            "period": r.period_label, "files": len(r.files), "sent_at": _iso(r.sent_at)}


@bp.route("/work-reports")
def work_reports():
    from app.routes.business.workreports.services import ensure_defaults, forms_for, overview, status
    from sqlalchemy.exc import IntegrityError

    try:
        if ensure_defaults(current_user.business):
            db.session.commit()
    except IntegrityError:
        db.session.rollback()
    me = current_user._get_current_object()
    if me.has_role(Role.ADMIN):
        form_code, person = request.args.get("form", ""), request.args.get("person", type=int)
        forms = scoped(WorkReportForm).order_by(WorkReportForm.id).all()
        query = scoped(WorkReport)
        chosen = next((f for f in forms if f.code == form_code), None)
        if chosen:
            query = query.filter(WorkReport.form_id == chosen.id)
        if person:
            query = query.filter(WorkReport.user_id == person)
        reports = query.order_by(WorkReport.sent_at.desc()).limit(60).all()
        people = {r.user_id: r.user_name for r in scoped(WorkReport).with_entities(WorkReport.user_id, WorkReport.user_name).distinct()}
        return {"admin": True, "forms": [_form_card(f) for f in forms],
                "overview": [{"form": _form_card(o["form"]), "sent": o["sent"], "expected": o["expected"],
                              "rows": [{"name": r["user"].full_name, "role": r["user"].role_label, "user_id": r["user"].id,
                                        "report": r["report"].code if r["report"] else None,
                                        "sent_at": _iso(r["report"].sent_at) if r["report"] else None,
                                        "due": bool(r["due"]), "done": r["done"], "of": r["of"]} for r in o["rows"]]}
                             for o in overview(me.business_id)],
                "reports": [_report_card(r) for r in reports],
                "people": [{"id": uid, "name": name} for uid, name in sorted(people.items(), key=lambda p: (p[1] or "").lower())],
                "chosen": chosen.code if chosen else "", "person": person or None}
    mine = [status(f, me) for f in forms_for(me)]
    history = scoped(WorkReport).filter(WorkReport.user_id == me.id).order_by(WorkReport.sent_at.desc()).limit(40).all()
    return {"admin": False,
            "mine": [{"form": _form_card(m["form"]), "due": bool(m["due"]), "when": m["when"],
                      "report": m["report"].code if m["report"] else None,
                      "sent_at": _iso(m["report"].sent_at) if m["report"] else None} for m in mine],
            "history": [_report_card(r) for r in history]}


def _file(f):
    return {"code": f.code, "filename": f.filename, "size": f.size, "image": bool(f.is_image), "mime": f.mime}


@bp.route("/work-reports/form/<code>")
def work_report_form(code):
    from app.models.business.work_report import period_label
    from app.routes.business.workreports.services import MAX_BYTES, MAX_FILES, ACCEPT, forms_for, status

    form = scoped(WorkReportForm).filter(WorkReportForm.code == (code or "").lower()).first()
    if form is None:
        return error(404, "not_found", "This report isn't there any more.")
    me = current_user._get_current_object()
    if me.has_role(Role.ADMIN) or form not in forms_for(me):
        return error(403, "forbidden", "This report isn't one you fill.")
    state = status(form, me)
    report = state["report"]
    return {"code": form.code, "title": form.title, "period": period_label(form.frequency, state["period"]),
            "frequency": form.frequency, "questions": form.questions or [],
            "answers": report.answers if report else {}, "files": [_file(f) for f in report.files] if report else [],
            "sent_at": _iso(report.sent_at) if report else None,
            "max_files": MAX_FILES, "max_mb": MAX_BYTES // 1_000_000, "accept": ACCEPT}


@bp.route("/work-reports/r/<code>")
def work_report_view(code):
    from app.routes.business.workreports.services import can_change, can_read

    report = scoped(WorkReport).filter(WorkReport.code == (code or "").lower()).first()
    if report is None or not can_read(report, current_user):
        return error(404, "not_found", "This report isn't there any more.")
    answers = []
    for q in report.form.questions or []:
        if q["id"] in report.answers:
            a = report.answers[q["id"]]
            text = ", ".join(a) if isinstance(a, list) else (f"{a:,.10g}" if isinstance(a, (int, float)) else str(a))
            answers.append({"label": q["label"], "text": text})
    return {"code": report.code, "title": report.form.title, "form_code": report.form.code, "name": report.user_name,
            "period": report.period_label, "sent_at": _iso(report.sent_at), "updated_at": _iso(report.updated_at),
            "answers": answers, "files": [_file(f) for f in report.files],
            "can_change": can_change(report, current_user), "can_delete": current_user.has_role(Role.ADMIN)}


@bp.route("/work-reports/builder")
@bp.route("/work-reports/builder/<code>")
def work_report_builder(code=None):
    from app.models.business.work_report import FREQUENCIES, WEEKDAYS
    from app.routes.business.surveys.services import MAX_QUESTIONS
    from app.routes.business.workreports.services import KINDS, fills_reports

    stop = _need(Role.ADMIN, "Changing work reports")
    if stop:
        return stop
    form = None
    if code:
        form = scoped(WorkReportForm).filter(WorkReportForm.code == code.lower()).first()
        if form is None:
            return error(404, "not_found", "This report isn't there any more.")
    staff = [u for u in scoped(User).filter(User.is_active_account.is_(True)).order_by(User.full_name) if fills_reports(u)]
    return {"code": form.code if form else None, "title": form.title if form else "",
            "frequency": form.frequency if form else "daily", "days": list(form.days) if form else [0, 1, 2, 3, 4, 5],
            "everyone": bool(form.everyone) if form else True, "people": [p.id for p in form.people] if form else [],
            "questions": form.questions if form else [], "active": bool(form.is_active) if form else True,
            "draft": bool(form.draft) if form else True,
            "sent": bool(form and form.reports),
            "staff": [{"id": u.id, "name": u.full_name, "role": u.role_label} for u in staff],
            "weekdays": WEEKDAYS, "frequencies": [{"key": k, "label": v} for k, v in FREQUENCIES.items()],
            "kinds": [{"key": k, "label": v} for k, v in KINDS.items()], "max_questions": MAX_QUESTIONS}


# ================================================================ Trackers

def _tracker(code):
    from app.models import BusinessTracker

    return scoped(BusinessTracker).filter(BusinessTracker.code == (code or "").lower()).first()


@bp.route("/trackers", methods=["GET", "POST"])
def trackers():
    from app.models import BusinessTracker
    from app.routes.business.reports.trackers import trackers_of_business
    from app.utils.tracker_table import MAX_TRACKERS, TrackerError, blank, clean_title, new_code

    stop = _need(Role.MANAGER, "Trackers")
    if stop:
        return stop
    if request.method == "GET":
        return {"trackers": trackers_of_business(), "currency": current_user.business.currency, "most": MAX_TRACKERS}
    body = request.get_json(silent=True) or {}
    try:
        title = clean_title(body.get("title"))
        if scoped(BusinessTracker).count() >= MAX_TRACKERS:
            raise TrackerError(f"A business can have at most {MAX_TRACKERS} trackers.")
    except TrackerError as e:
        return error(422, "invalid", str(e), field="title")
    code = new_code()
    while BusinessTracker.query.filter_by(code=code).first():
        code = new_code()
    t = BusinessTracker(business_id=current_user.business_id, code=code, title=title, data=blank(),
                        created_by_name=current_user.full_name)
    db.session.add(t)
    audit("tracker.create", f"Tracker {title}")
    db.session.commit()
    return {"code": t.code, "title": t.title}


@bp.route("/trackers/<code>", methods=["GET", "POST"])
def tracker(code):
    from app.utils.tracker_table import LIMITS, TrackerError, clean, clean_title

    stop = _need(Role.MANAGER, "Trackers")
    if stop:
        return stop
    t = _tracker(code)
    if t is None:
        return error(404, "not_found", "This tracker isn't there any more.")
    if request.method == "GET":
        return {"code": t.code, "title": t.title, "data": t.data, "limits": LIMITS, "currency": current_user.business.currency}
    body = request.get_json(silent=True) or {}
    try:
        t.data = clean(body.get("data"))
        title = body.get("title")
        if title is not None and " ".join(str(title).split()):
            t.title = clean_title(title)
    except TrackerError as e:
        db.session.rollback()
        return error(422, "invalid", str(e))
    db.session.commit()
    return {"ok": True, "title": t.title}


@bp.route("/trackers/<code>/delete", methods=["POST"])
def tracker_delete(code):
    stop = _need(Role.MANAGER, "Trackers")
    if stop:
        return stop
    t = _tracker(code)
    if t is None:
        return error(404, "not_found", "This tracker isn't there any more.")
    audit("tracker.delete", f"Tracker {t.title}")
    db.session.delete(t)
    db.session.commit()
    return {"ok": True, "message": f"Tracker {t.title} deleted."}


# ================================================================ Punch

@bp.route("/punch", methods=["GET", "POST"])
def punch():
    from app.routes.business.reports.punch import TEAM_DEFAULT, TEAM_RANGES, clock, clock_state, history, team_log

    me = current_user._get_current_object()
    if request.method == "POST":
        want = (request.get_json(silent=True) or {}).get("action")
        state = clock_state(me)
        if want not in ("in", "out") or (want == "in") != state["in"]:     # a second tap does nothing
            clock(me)
            db.session.commit()
    c = clock_state(me)
    admin = me.has_role(Role.ADMIN)
    days = request.args.get("days", TEAM_DEFAULT, type=int)
    days = days if days in dict(TEAM_RANGES) else TEAM_DEFAULT
    out = {"in": c["in"], "since": _clock(c["since"]), "first": _clock(c["first"]), "worked": c["worked_label"],
           "times": c["times"], "today": c["today"].isoformat(),
           "rows": [{"in": _clock(r["in"]), "out": _clock(r["out"]), "open": r["open"], "time": r["time"]} for r in c["rows"]],
           "history": [{"day": d["day"].isoformat(), "in": _clock(d["in"]), "out": _clock(d["out"]), "hours": d["hours"],
                        "missing": d["missing"], "times": d["times"]} for d in history(me)],
           "can_report": me.has_role(Role.MANAGER), "admin": admin, "team": None,
           "ranges": [{"days": k, "label": label} for k, label in TEAM_RANGES]}
    if admin:
        team = team_log(me, days)
        out["team"] = {"range": team["range"], "working": team["working"], "today": team["today"],
                       "missing": team["missing"], "total": team["total"], "more": team["more"], "people": team["people"],
                       "days": [{"day": g["day"].isoformat(), "count": g["count"], "total": g["total"],
                                 "rows": [{"name": r["name"], "role": r["role"], "username": r["username"],
                                           "in": _clock(r["in"]), "out": _clock(r["out"]), "time": r["time"],
                                           "status": r["status"], "id": r["id"], "set_by": r["set_by"],
                                           "out_min": r.get("out_min", ""), "out_max": r.get("out_max", "")}
                                          for r in g["rows"]]} for g in team["days"]]}
    if admin:
        from app.routes.business.reports.timesheet import day_from, timesheet

        s = timesheet(me, day_from(request.args.get("day")))
        out["sheet"] = {
            "day": s["day"].isoformat(), "today": s["today"], "latest": s["latest"].isoformat(),
            "prev": s["prev"].isoformat(), "next": s["next"].isoformat() if s["next"] else None,
            "total": s["total"], "working": s["working"],
            "rows": [{"name": r["name"], "username": r["username"], "role": r["role"], "first": _clock(r["first"]),
                      "last": _clock(r["last"]) if r["status"] == "done" else "", "status": r["status"],
                      "times": r["times"], "hours": r["hours"], "bars": r["bars"], "id": r["id"],
                      "out_min": r.get("out_min", ""), "out_max": r.get("out_max", "")} for r in s["rows"]],
            "week_days": [d.isoformat() for d in s["week_days"]],
            "week": [{"name": w["name"], "days": w["days"], "total": w["total"]} for w in s["week"]]}
    return out



# ================================================================ Weekly reports (administrators)

def _weekly_card(r):
    from app.routes.business.reports.weekly import sent_list, week_label

    n, sent = r.numbers, sent_list(r)
    return {"code": r.code, "week": week_label(r.week_start, r.week_end), "start": r.week_start.isoformat(),
            "end": r.week_end.isoformat(), "reviewed": bool(r.reviewed_at), "reviewed_by": r.reviewed_by_name or "",
            "emailed": len({s["email"] for s in sent}), "currency": n.get("currency", ""),
            "orders": n["orders"]["total"], "purchases": n["purchases"]["total"], "net": n["profit"]["net"]}


def _major(value, currency):
    from app.utils.money import major_number

    return major_number(value or 0, currency)


@bp.route("/weekly")
def weekly_reports():
    from app.models import WeeklyReport
    from app.routes.business.reports.weekly import last_week
    from app.utils.tenant import for_business

    stop = _need(Role.ADMIN, "Weekly reports")
    if stop:
        return stop
    rows = (for_business(WeeklyReport, current_user.business_id).order_by(WeeklyReport.week_end.desc()).limit(104).all())
    cards = [_weekly_card(r) for r in rows]
    for c in cards:
        for k in ("orders", "purchases", "net"):
            c[k] = _major(c[k], c["currency"])
    first = last_week(current_user.business)[1].toordinal() + 7
    from datetime import date

    return {"reports": cards, "next_end": date.fromordinal(first).isoformat()}


@bp.route("/weekly/<code>")
def weekly_report(code):
    import json as _json
    from datetime import datetime

    from app.models import WeeklyReport
    from app.routes.business.reports.weekly import company_people, sent_list
    from app.utils.tenant import for_business

    stop = _need(Role.ADMIN, "Weekly reports")
    if stop:
        return stop
    r = for_business(WeeklyReport, current_user.business_id).filter(WeeklyReport.code == code).first()
    if r is None:
        return error(404, "not_found", "That weekly report isn't there any more.")
    n = _json.loads(r.data)
    cur = n["currency"]
    m = lambda v: _major(v, cur)                                        # noqa: E731
    sent = sent_list(r)
    return {
        **_weekly_card(r), "made": _clock(r.made_at), "made_day": _iso(r.made_at),
        "orders": {"count": n["orders"]["count"], "total": m(n["orders"]["total"]), "paid": m(n["orders"]["paid"]),
                   "pending": m(n["orders"]["pending"])},
        "purchases": {"count": n["purchases"]["count"], "total": m(n["purchases"]["total"])},
        "profit": {k: m(v) for k, v in n["profit"].items()},
        "people": [dict(x, order_total=m(x["order_total"]), profit=m(x["profit"]), purchase_total=m(x["purchase_total"]))
                   for x in n["people"]],
        "owing": [dict(x, owed=m(x["owed"])) for x in n["owing"]], "owing_total": m(n["owing_total"]),
        "days": [dict(d, total=m(d["total"])) for d in n["days"]],
        "products": [dict(x, revenue=m(x["revenue"]), profit=m(x["profit"])) for x in n["products"]],
        "sent": [{"name": s.get("name", ""), "email": s["email"], "by": s.get("by", ""),
                  "at": _clock(datetime.fromisoformat(s["at"])), "day": s["at"][:10]} for s in sent],
        "people_to_email": [{"id": u.id, "name": u.full_name, "role": Role.LABELS.get(u.role, ""), "email": u.email or "",
                             "sent": any(s.get("user_id") == u.id for s in sent)}
                            for u in company_people(current_user.business_id)],
    }
