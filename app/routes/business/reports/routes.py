"""Reports (/<business>/reports) as PDF or Excel. Managers: sales, stock, rentals; administrators: all."""
from datetime import date, datetime, timedelta

from flask import abort, render_template, request, send_file
from flask_login import current_user

from app.models import Role
from app.routes.business.reports import bp
from app.routes.business.reports.data import DETAILS, REPORTS, build
from app.routes.business.reports.exports import EXPORTS, allowed_exports, build_export
from app.utils.audit import audit
from app.utils.periods import PERIODS, period_range
from app.utils.permissions import require_role
from app.utils.timezones import business_today

FORMATS = {"pdf": ("application/pdf", "pdf"),
           "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx")}


WHO = {Role.ADMIN: "Administrators", Role.MANAGER: "Managers and administrators"}


def allowed_reports(user):
    return [(key, title, text) for key, (title, role, text) in REPORTS.items() if user.has_role(role)]


def report_guide(user):
    """For the explanations on the Reports page: each report the person may make, what is in it and who can."""
    return [{"key": key, "title": title, "text": text, "details": DETAILS.get(key, []), "who": WHO.get(role, "")}
            for key, (title, role, text) in REPORTS.items() if user.has_role(role)]


def _page(error=None, status=200, data_error=None):
    return render_template("business/reports/index.html", page_title="Reports", page_detail="PDF and Excel",
                           reports=allowed_reports(current_user), guide=report_guide(current_user), periods=PERIODS,
                           exports=allowed_exports(current_user), today=business_today(), error=error,
                           data_error=data_error), status


def _dates():
    """The period asked for: (start, end_exclusive, label) — or a message saying what is wrong."""
    period = request.args.get("period", "this_month")
    if period == "custom":
        try:
            start = date.fromisoformat(request.args.get("start", ""))
            end = date.fromisoformat(request.args.get("end", ""))
        except ValueError:
            return None, None, None, "Pick a start and an end date."
        if end < start:
            return None, None, None, "The end date is before the start date."
        return start, end + timedelta(days=1), f"{start:%d %b %Y} – {end:%d %b %Y}", None
    if period not in dict(PERIODS):
        period = "this_month"
    start, end, label = period_range(period)
    return start, end, label, None


@bp.route("/")
@require_role(Role.MANAGER)
def index():
    return _page(request.args.get("error"))


@bp.route("/download")
@require_role(Role.MANAGER)
def download():
    key = request.args.get("report", "")
    fmt = request.args.get("format", "pdf")
    if not key:
        return _page("Choose a report.", 422)
    if key not in REPORTS or fmt not in FORMATS:
        abort(404)
    if not current_user.has_role(REPORTS[key][1]):
        abort(403)
    start, end, label, problem = _dates()
    if problem:
        return _page(problem, 422)
    report = build(key, current_user.business, current_user, start, end, label, now=datetime.now())
    return _send(report, fmt, key, label, "report")


@bp.route("/data")
@require_role(Role.MANAGER)
def data():
    """Data downloads: the records behind Sales, Stock, Rentals, Finance and Employees, as PDF or Excel."""
    key = request.args.get("data", "")
    fmt = request.args.get("format", "pdf")
    if not key:
        return _page(status=422, data_error="Choose what to download.")
    if key not in EXPORTS or fmt not in FORMATS:
        abort(404)
    if not current_user.has_role(EXPORTS[key][1]):
        abort(403)
    start, end, label, problem = _dates()
    if problem:
        return _page(status=422, data_error=problem)
    report = build_export(key, current_user.business, current_user, start, end, label, now=datetime.now())
    return _send(report, fmt, f"{key}-data", label, "data_download")


def _send(report, fmt, name_key, label, action):
    """The PDF or Excel file, recorded in the activity log."""
    if fmt == "pdf":
        from app.routes.business.reports.pdf import render
    else:
        from app.routes.business.reports.excel import render
    data = render(report)
    audit(action, f"{name_key} {fmt} {label}")
    from app.extensions import db
    db.session.commit()
    mimetype, ext = FORMATS[fmt]
    slug = label.lower().replace(" – ", "-to-").replace(" ", "-")
    name = f"{report.business.username}-{name_key}-{slug}.{ext}"
    response = send_file(__import__("io").BytesIO(data), mimetype=mimetype, as_attachment=True, download_name=name)
    response.headers["Cache-Control"] = "private, no-store"
    return response
