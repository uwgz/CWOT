"""Weekly reports (Reports → Weekly, administrators). Every week runs Sunday to Saturday; as soon as its Saturday is
over (in the business's time zone) CountWellOne prepares the report by itself: orders, purchases, profit or loss,
who did what, and the customers who owe. Kept as it was that day. Administrators review it here and email it to
people of the company they choose (accounts with an email; the full report as a PDF). Nobody else sees this page.

Prepared by the daily scheduled job (platform /cron/subscriptions) and, should that not run, by the first page an
administrator opens after the Saturday (prepare_due)."""
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from flask import abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Business, Partner, Role, Sale, StockMovement, User, WeeklyReport
from app.models.mixins import as_utc, utcnow
from app.routes.business.reports import bp
from app.utils.audit import audit
from app.utils.permissions import require_role
from app.utils.tenant import for_business
from app.utils.timezones import business_zone, zone
from app.utils.tracker_table import new_code
from config import BUSINESS_PREFIX

SATURDAY = 5                                   # date.weekday(): the last day of a week


def last_week(business, now=None):
    """(Sunday, Saturday) of the latest week that is over in the business's time zone."""
    today = (now or datetime.now(timezone.utc)).astimezone(zone(business_zone(business))).date()
    saturday = today - timedelta(days=(today.weekday() - SATURDAY) % 7 or 7)
    return saturday - timedelta(days=6), saturday


def week_label(start, end):
    """13–19 Dec 2026 · 27 Dec 2026 – 2 Jan 2027"""
    if start.year != end.year:
        return f"{start.day} {start:%b %Y} – {end.day} {end:%b %Y}"
    if start.month != end.month:
        return f"{start.day} {start:%b} – {end.day} {end:%b %Y}"
    return f"{start.day}–{end.day} {end:%b %Y}"


# ---------------------------------------------------------------- the numbers
def _tasks(business, start, end):
    """To do: each person's given tasks that week, done and missed (app/routes/business/todo/services.py)."""
    from app.routes.business.todo.services import week_numbers

    return week_numbers(business.id, start, end)


def numbers(business, start, end):
    """Everything in the report for [start, end] (both days in), in the smallest unit of the currency."""
    from app.routes.business.finance.profit import profit_by_product, profit_summary

    bid, after = business.id, end + timedelta(days=1)
    p = profit_summary(bid, start, after)
    sales = (for_business(Sale, bid).filter(Sale.sold_on >= start, Sale.sold_on <= end)
             .order_by(Sale.sold_on, Sale.number).all())
    cost = defaultdict(int)                       # an order's cost of goods: its stock movements ("Sale S-INV-12")
    for note, total in (for_business(StockMovement, bid)
                        .filter(StockMovement.kind == "sale", StockMovement.occurred_on >= start,
                                StockMovement.occurred_on <= end)
                        .with_entities(StockMovement.note, func.sum(StockMovement.total_cost))
                        .group_by(StockMovement.note)):
        cost[note] += int(total or 0)
    people = {}

    def person(user_id, user):
        return people.setdefault(user_id, {
            "name": user.full_name if user else "Account removed", "role": Role.LABELS.get(user.role, "") if user else "",
            "orders": 0, "order_total": 0, "profit": 0, "purchases": 0, "purchase_total": 0})

    days = {start + timedelta(days=i): [0, 0] for i in range(7)}
    for s in sales:
        who = person(s.created_by_id, s.created_by)
        who["orders"] += 1
        who["order_total"] += s.total
        who["profit"] += s.total - cost.get(f"Sale {s.invoice_no}", 0)
        days[s.sold_on][0] += 1
        days[s.sold_on][1] += s.total

    bought = (for_business(StockMovement, bid)
              .filter(StockMovement.kind == "purchase", StockMovement.occurred_on >= start,
                      StockMovement.occurred_on <= end).all())
    purchases = {}
    for m in bought:                              # one purchase = one P-INV number (several products)
        key = m.txn_no or f"#{m.id}"
        purchases.setdefault(key, [m.user_id, m.user, 0])[2] += m.total_cost
    for user_id, user, total in purchases.values():
        who = person(user_id, user)
        who["purchases"] += 1
        who["purchase_total"] += total

    owing = []
    for pid, owed, n, since in (db.session.query(Sale.partner_id, func.sum(Sale.total - Sale.paid_amount),
                                                 func.count(Sale.id), func.min(Sale.sold_on))
                                .filter(Sale.business_id == bid, Sale.partner_id.isnot(None),
                                        Sale.paid_amount < Sale.total).group_by(Sale.partner_id)):
        customer = db.session.get(Partner, pid)
        owing.append({"name": customer.name if customer else "Customer removed", "phone": (customer.phone or "") if customer else "",
                      "owed": int(owed or 0), "orders": n, "since": since.isoformat()})
    owing.sort(key=lambda o: -o["owed"])

    return {
        "currency": business.currency,
        "orders": {"count": len(sales), "total": sum(s.total for s in sales), "paid": sum(s.paid for s in sales),
                   "pending": sum(s.pending for s in sales)},
        "purchases": {"count": len(purchases), "total": sum(t for _, _, t in purchases.values())},
        "profit": {"sales": p["sales"], "returns": p["returns"], "cogs": p["cogs"], "gross": p["gross"],
                   "other_income": p["other_income_total"], "running": p["running_total"], "salaries": p["salaries"],
                   "net": p["net"]},
        "people": sorted(people.values(), key=lambda x: (-x["order_total"], -x["purchase_total"], x["name"].lower())),
        "owing": owing, "owing_total": sum(o["owed"] for o in owing),
        "tasks": _tasks(business, start, end),
        "days": [{"day": d.isoformat(), "orders": n, "total": t} for d, (n, t) in days.items()],
        "products": [{"name": x["name"], "quantity": x["quantity"], "revenue": x["revenue"], "profit": x["profit"]}
                     for x in profit_by_product(bid, start, after, limit=5)],
    }


# ---------------------------------------------------------------- preparing
def prepare(business, start, end, now=None):
    """The report of that week (made once: a second one at the same moment is ignored). The caller commits."""
    report = WeeklyReport(business_id=business.id, code=new_code(), week_start=start, week_end=end,
                          data=json.dumps(numbers(business, start, end)), made_at=now or utcnow())
    try:
        with db.session.begin_nested():
            db.session.add(report)
            db.session.flush()
    except IntegrityError:                         # prepared by another request or the scheduler just now
        return None
    from app.routes.business.notifications.services import notify, people_with_role

    title = f"Weekly report ready: {week_label(start, end)}"
    link = BUSINESS_PREFIX + f"/reports/weekly/{report.code}"
    notify(business.id, people_with_role(business.id, Role.ADMIN), kind="report", key=f"weekly:{report.code}",
           title=title, body="Orders, purchases, profit, who did what and who owes. Review it, then email it to whoever "
                             "you choose.", link=link,
           email={"subject": title, "tone": "info", "button": ("Review the report", link)})
    return report


def prepare_due(business, now=None):
    """The latest week's report, if its Saturday is over and it isn't made yet (and the business existed then)."""
    start, end = last_week(business, now)
    if as_utc(business.created_at).date() > end:
        return None
    if for_business(WeeklyReport, business.id).filter(WeeklyReport.week_end == end).first():
        return None
    return prepare(business, start, end, now)


def prepare_all(now=None):
    """The scheduled job: every business and branch that is on."""
    made = 0
    for business in Business.query.filter(Business.is_active.is_(True)).all():
        try:
            made += prepare_due(business, now) is not None
            db.session.commit()
        except Exception:  # noqa: BLE001 - one business never stops the others
            db.session.rollback()
            current_app.logger.exception("Weekly report for %s failed", business.username)
    return made


@bp.before_app_request
def _weekly_when_due():
    """Should the scheduler not have run: the first page an administrator opens after the Saturday prepares it."""
    if request.endpoint in (None, "static") or request.method != "GET" or current_app.config.get("TESTING"):
        return
    user = current_user
    if not getattr(user, "is_authenticated", False) or getattr(user, "kind", "") != "business":
        return
    try:
        if not user.has_role(Role.ADMIN):
            return
        mark = f"{user.business_id}:{last_week(user.business)[1].isoformat()}"
        if session.get("weekly_checked") == mark:
            return
        prepare_due(user.business)
        db.session.commit()
        session["weekly_checked"] = mark
    except Exception:  # noqa: BLE001 - never stops a page
        db.session.rollback()
        current_app.logger.exception("Weekly report check failed")


# ---------------------------------------------------------------- the PDF that is emailed
def as_pdf(report, business, user=None):
    from app.routes.business.reports.data import Column, Report, Section, row
    from app.routes.business.reports.pdf import render

    n = report.numbers
    p, o, b = n["profit"], n["orders"], n["purchases"]
    pct = (lambda v: v * 100 / p["sales"]) if p["sales"] else (lambda v: None)
    summary = [row("Orders", o["count"], o["total"]), row("   paid", None, o["paid"]),
               row("   still to pay", None, o["pending"]), row("Purchases (stock bought)", b["count"], b["total"]),
               row("Customers who owe us (today)", len(n["owing"]), n["owing_total"])]
    pl = ([row("Sales before returns", p["sales"] + p["returns"], pct(p["sales"] + p["returns"])),
           row("Returned by customers", -p["returns"], pct(p["returns"])),
           row("Sales after returns", p["sales"], pct(p["sales"]))] if p["returns"] else [row("Sales", p["sales"], pct(p["sales"]))])
    pl += [row("Cost of goods sold", -p["cogs"], pct(p["cogs"])),
           row("Gross profit", p["gross"], pct(p["gross"]), style="total")]
    pl += [row("Other income", p["other_income"], pct(p["other_income"]))] if p["other_income"] else []
    pl += [row("Running costs", -p["running"], pct(p["running"])), row("Salaries", -p["salaries"], pct(p["salaries"])),
           row("Net profit" if p["net"] >= 0 else "Net loss", p["net"], pct(p["net"]), style="total")]
    people = [row(x["name"], x["role"], x["orders"], x["order_total"], x["profit"], x["purchases"], x["purchase_total"])
              for x in n["people"]]
    owing = [row(x["name"], x["phone"], x["orders"], date.fromisoformat(x["since"]), x["owed"]) for x in n["owing"]]
    if owing:
        owing.append(row("Total", "", sum(x["orders"] for x in n["owing"]), None, n["owing_total"], style="total"))
    days = [row(date.fromisoformat(d["day"]), d["orders"], d["total"]) for d in n["days"]]
    tasks = [row(x["name"], x["done"], x["missed"], x["done"] * 100 / (x["done"] + x["missed"]) if x["done"] + x["missed"] else None)
             for x in n.get("tasks") or []]
    sections = [
        Section("This week", [Column("What"), Column("How many", "int"), Column("Amount", "money")], summary),
        Section("Profit or loss", [Column("Line"), Column("Amount", "money"), Column("% of sales", "pct")], pl,
                note="Sales are counted when the order is made; running costs and salaries are those dated this week."),
        Section("Who did what", [Column("Person"), Column("Role"), Column("Orders", "int"), Column("Order value", "money"),
                                 Column("Profit on orders", "money"), Column("Purchases", "int"),
                                 Column("Purchase value", "money")], people,
                note="Profit on orders: what the orders sold for minus what the goods cost (before returns, running "
                     "costs and salaries)."),
        *([Section("Tasks", [Column("Person"), Column("Done", "int"), Column("Missed", "int"), Column("Done %", "pct")], tasks,
                   note="Tasks given in To do: each day a repeating task was due counts once; private tasks don't count.")]
          if tasks else []),
        Section("Customers who owe us", [Column("Customer"), Column("Phone"), Column("Orders", "int"),
                                         Column("Oldest unpaid", "date"), Column("Owed", "money")], owing,
                note="As it was when the report was prepared."),
        Section("Day by day", [Column("Day", "date"), Column("Orders", "int"), Column("Order value", "money")], days),
    ]
    if n["products"]:
        sections.append(Section("Best-selling products", [Column("Product"), Column("Sold", "int"),
                                                          Column("Revenue", "money"), Column("Gross profit", "money")],
                                [row(x["name"], x["quantity"], x["revenue"], x["profit"]) for x in n["products"]]))
    pdf = Report(key="weekly", title="Weekly report", period=week_label(report.week_start, report.week_end),
                 start=report.week_start, end=report.week_end, sections=sections, business=business, user=user,
                 generated_at=as_utc(report.made_at).astimezone(zone(business_zone(business))).replace(tzinfo=None))
    return render(pdf)


def pdf_name(report):
    return f"Weekly report {report.week_start:%d %b} to {report.week_end:%d %b %Y}.pdf"


# ---------------------------------------------------------------- emailing it
def email_report(report, business, user, people):
    """Send the report to each person's email (the summary in the email, the full report attached as a PDF)."""
    from app.utils.mail import send_email

    n, cur = report.numbers, business.currency
    from app.utils.money import fmt

    p, o, b = n["profit"], n["orders"], n["purchases"]
    week = week_label(report.week_start, report.week_end)
    attachment = (pdf_name(report), as_pdf(report, business, user), "application", "pdf")
    rows = [("Orders", f"{o['count']} · {fmt(o['total'], cur, True)}"),
            ("Purchases", f"{b['count']} · {fmt(b['total'], cur, True)}"),
            ("Gross profit", fmt(p["gross"], cur, True)),
            ("Net profit" if p["net"] >= 0 else "Net loss", fmt(p["net"], cur, True)),
            ("Customers who owe us", f"{len(n['owing'])} · {fmt(n['owing_total'], cur, True)}")]
    for person in people:
        send_email(person.email, f"Weekly report, {week}", title=f"Weekly report: {week}",
                   intro=f"Hi {person.first_name}, {user.full_name} shared {business.name}'s report for the week of {week}.",
                   rows=rows, paragraphs=[], after=["The full report is attached: who did what, the customers who "
                                                    "owe us, day by day and the best-selling products."],
                   business=business.company, tone="info", attachments=[attachment])


# ---------------------------------------------------------------- pages (administrators only)
def _mine(code):
    report = for_business(WeeklyReport, current_user.business_id).filter(WeeklyReport.code == code).first()
    if report is None:
        abort(404)
    return report


def sent_list(report):
    try:
        return json.loads(report.shared_with or "[]")
    except ValueError:
        return []


def company_people(business_id):
    """Who it may be emailed to: the business's own accounts that are on (those without an email are listed, not
    chosen). Nobody outside the company."""
    return (for_business(User, business_id).filter(User.is_active_account.is_(True))
            .order_by(User.full_name).all())


@bp.route("/weekly/")
@require_role(Role.ADMIN)
def weekly():
    reports = (for_business(WeeklyReport, current_user.business_id).order_by(WeeklyReport.week_end.desc())
               .limit(104).all())
    end = last_week(current_user.business)[1]
    return render_template("business/reports/weekly.html", page_title="Weekly reports", page_detail="Every Saturday",
                           reports=reports, week_label=week_label, sent_list=sent_list,
                           next_end=end + timedelta(days=7))


@bp.route("/weekly/<code>")
@require_role(Role.ADMIN)
def weekly_view(code):
    report = _mine(code)
    return render_template("business/reports/weekly_view.html", page_title="Weekly report",
                           page_detail=week_label(report.week_start, report.week_end), report=report,
                           n=report.numbers, week=week_label(report.week_start, report.week_end),
                           sent=[dict(s, at=datetime.fromisoformat(s["at"])) for s in sent_list(report)],
                           people=company_people(current_user.business_id), Role=Role,
                           open_share=request.args.get("share") == "1",
                           day_text=lambda iso: date.fromisoformat(iso).strftime("%d %b %Y"),
                           made=as_utc(report.made_at).astimezone(zone(business_zone(current_user.business)))
                           .strftime("%d %b, %H:%M"))


@bp.route("/weekly/<code>/pdf")
@require_role(Role.ADMIN)
def weekly_pdf(code):
    from flask import send_file
    from io import BytesIO

    report = _mine(code)
    return send_file(BytesIO(as_pdf(report, current_user.business, current_user)), mimetype="application/pdf",
                     download_name=pdf_name(report), as_attachment=request.args.get("download") == "1")


@bp.route("/weekly/<code>/reviewed", methods=["POST"])
@require_role(Role.ADMIN)
def weekly_reviewed(code):
    report = _mine(code)
    if report.reviewed_at:
        report.reviewed_at = report.reviewed_by_name = None
    else:
        report.reviewed_at, report.reviewed_by_name = utcnow(), current_user.full_name
    audit("weekly_report.reviewed", f"{report.week_end.isoformat()}: {'yes' if report.reviewed_at else 'no'}")
    db.session.commit()
    flash("Marked as reviewed." if report.reviewed_at else "Marked as not reviewed.", "success")
    return redirect(url_for("reports.weekly_view", code=code))


@bp.route("/weekly/<code>/share", methods=["POST"])
@require_role(Role.ADMIN)
def weekly_share(code):
    """Email it to the people chosen: accounts of this business only, with an email. Reviewed from then on."""
    report = _mine(code)
    wanted = {int(i) for i in request.form.getlist("people") if str(i).isdigit()}
    people = [u for u in company_people(current_user.business_id) if u.id in wanted and u.email]
    if not people:
        flash("Choose at least one person with an email.", "error")
        return redirect(url_for("reports.weekly_view", code=code, share=1))
    email_report(report, current_user.business, current_user, people)
    now = utcnow()
    report.shared_with = json.dumps(sent_list(report) + [{"user_id": u.id, "name": u.full_name, "email": u.email,
                                                          "at": now.isoformat(), "by": current_user.full_name}
                                                         for u in people])
    if not report.reviewed_at:
        report.reviewed_at, report.reviewed_by_name = now, current_user.full_name
    audit("weekly_report.emailed", f"{report.week_end.isoformat()} to {', '.join(u.full_name for u in people)}")
    db.session.commit()
    flash(f"Emailed to {people[0].full_name}." if len(people) == 1 else f"Emailed to {len(people)} people.", "success")
    return redirect(url_for("reports.weekly_view", code=code))


@bp.route("/weekly/<code>/again", methods=["POST"])
@require_role(Role.ADMIN)
def weekly_again(code):
    """Prepare its numbers again (an order of that week was entered or corrected late). Not yet emailed only."""
    report = _mine(code)
    if sent_list(report):
        flash("This report was already emailed, so it stays as it was sent.", "error")
        return redirect(url_for("reports.weekly_view", code=code))
    report.data = json.dumps(numbers(current_user.business, report.week_start, report.week_end))
    report.made_at = utcnow()
    audit("weekly_report.again", report.week_end.isoformat())
    db.session.commit()
    flash("Prepared again with today's records.", "success")
    return redirect(url_for("reports.weekly_view", code=code))
