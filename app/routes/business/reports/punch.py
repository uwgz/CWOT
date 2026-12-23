"""Punch (Reports → Punch): clock in and out (times only). A reminder shows on the first page of the day until the
person clocks in; when Settings → Clock in requires it, on every page."""
from datetime import datetime, timedelta, timezone

from flask import flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Attendance, Role
from app.models.mixins import as_utc
from app.routes.business.reports import bp
from app.utils.audit import audit
from app.utils.permissions import require_role
from app.utils.tenant import for_business
from app.utils.timezones import local_now, name_for, zone
from app.utils.ui import local_time

MAX_SHIFT_HOURS = 24                                # a clock-out set by an administrator: at most this after clocking in


def _rows(user, first_day, last_day=None):
    q = for_business(Attendance, user.business_id).filter(Attendance.user_id == user.id, Attendance.day >= first_day)
    if last_day:
        q = q.filter(Attendance.day <= last_day)
    return q.order_by(Attendance.day, Attendance.clock_in).all()


def hours_label(seconds):
    """8 h 05 min · 45 min · 0 min"""
    minutes = int(seconds or 0) // 60
    h, m = divmod(minutes, 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def clock_state(user, now=None):
    """Clocked in or out, since when, today's stretches and the time worked today."""
    now = now or datetime.now(timezone.utc)
    today = local_now(user, now).date()
    rows = _rows(user, today, today)
    current = next((r for r in reversed(rows) if r.is_open), None)
    worked = sum(r.seconds(now) for r in rows)
    return {"in": current is not None, "since": current.clock_in if current else None,
            "first": rows[0].clock_in if rows else None, "worked": worked, "worked_label": hours_label(worked),
            "times": len(rows), "today": today,
            "rows": [{"in": r.clock_in, "out": r.clock_out, "open": r.is_open, "time": hours_label(r.seconds(now))}
                     for r in rows]}


def clock(user, now=None):
    """Clock in when out, out when in. Returns "in" or "out"."""
    now = now or datetime.now(timezone.utc)
    today = local_now(user, now).date()
    current = (for_business(Attendance, user.business_id)
               .filter(Attendance.user_id == user.id, Attendance.day == today, Attendance.clock_out.is_(None))
               .order_by(Attendance.clock_in.desc()).first())
    if current:
        current.clock_out = now
        audit("attendance.clock_out", user.full_name)
        return "out"
    db.session.add(Attendance(business_id=user.business_id, user_id=user.id, user_name=user.full_name,
                              day=today, clock_in=now))
    audit("attendance.clock_in", user.full_name)
    return "in"


def _out_range(user, a, now):
    """A forgotten clock-out: the times an administrator may set (datetime-local values, the person's clock)."""
    local = lambda moment: local_now(user, moment).strftime("%Y-%m-%dT%H:%M")
    start = as_utc(a.clock_in)
    return {"out_min": local(start + timedelta(minutes=1)),
            "out_max": local(min(now, start + timedelta(hours=MAX_SHIFT_HOURS)))}


@bp.route("/punch/")
@require_role(Role.VIEW_ONLY)
def punch():
    from app.routes.business.reports.timesheet import day_from, timesheet, today_summary

    return render_template("business/reports/punch.html", page_title="Punch", page_detail="Clock in and out",
                           c=clock_state(current_user), now_tiles=today_summary(current_user),
                           can_report=current_user.has_role(Role.MANAGER),
                           sheet=timesheet(current_user, day_from(request.args.get("end")), day_from(request.args.get("day"))))


def _back():
    """After a change on the timesheet: the same week and day."""
    keep = {k: request.form[k] for k in ("end", "day") if request.form.get(k)}
    return redirect(url_for("reports.punch", **keep) + "#timesheet")


@bp.route("/punch/<int:attendance_id>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def punch_delete(attendance_id):
    """Timesheet (administrators): remove one clock-in, e.g. a double tap or a stretch nobody closed. Kept in the log."""
    a = for_business(Attendance, current_user.business_id).filter(Attendance.id == attendance_id).first_or_404()
    name = a.user.full_name if a.user else a.user_name
    out = a.clock_out.isoformat(timespec="minutes") if a.clock_out else "no clock-out"
    audit("attendance.delete", f"{name}: {a.day.isoformat()}, in {a.clock_in.isoformat(timespec='minutes')}, out {out}")
    db.session.delete(a)
    db.session.commit()
    return _back()


@bp.route("/punch/<int:attendance_id>/clock-out", methods=["POST"])
@require_role(Role.ADMIN)
def punch_set_out(attendance_id):
    """Timesheet (administrators): someone forgot to clock out; set about when they left (their time zone). The
    stretch then counts its hours, marked as set by this administrator. Kept in the log."""
    a = (for_business(Attendance, current_user.business_id).filter(Attendance.id == attendance_id)
         .with_for_update().populate_existing().first_or_404())
    back = _back()
    now = datetime.now(timezone.utc)
    if not a.is_open or a.day == local_now(current_user, now).date():
        flash("Only a clock-in left open from an earlier day can be closed here.", "error")
        return back
    try:
        at = datetime.strptime(request.form.get("at", ""), "%Y-%m-%dT%H:%M").replace(tzinfo=zone(name_for(current_user)))
    except ValueError:
        flash("Enter the day and time they left.", "error")
        return back
    if not as_utc(a.clock_in) < at <= min(now, as_utc(a.clock_in) + timedelta(hours=MAX_SHIFT_HOURS)):
        flash(f"The clock-out must be after the clock-in ({local_time(a.clock_in)}), within {MAX_SHIFT_HOURS} hours "
              "of it, and not later than now.", "error")
        return back
    a.clock_out, a.clock_out_by = at, current_user.full_name
    name = a.user.full_name if a.user else a.user_name
    audit("attendance.set_clock_out", f"{name}: {a.day.isoformat()}, in {as_utc(a.clock_in).isoformat(timespec='minutes')}, "
                                      f"out set to {at.isoformat(timespec='minutes')}")
    db.session.commit()
    flash(f"Clock-out set for {name}: {hours_label(a.seconds())} that day.", "success")
    return back


@bp.route("/punch/", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def punch_clock():
    want = request.form.get("action")                  # "in" / "out": a second tap from an old page does nothing
    state = clock_state(current_user)
    if want not in ("in", "out") or (want == "in") != state["in"]:
        clock(current_user)
        db.session.commit()
    if request.headers.get("X-Requested-With") == "fetch":
        state = clock_state(current_user)
        return jsonify(ok=True, **{"in": state["in"], "worked": state["worked_label"]})
    return redirect(url_for("reports.punch"))


def clocked_in_today(user, now=None):
    return (for_business(Attendance, user.business_id)
            .filter(Attendance.user_id == user.id, Attendance.day == local_now(user, now).date()).count()) > 0


def should_remind(user, now=None):
    """The clock-in pop-up: None, "hint" (once a day, can be closed) or "required" (every page until clocked in)."""
    if not getattr(user, "is_authenticated", False) or not getattr(user, "business_id", None):
        return None
    if getattr(user, "must_change_password", False) or request.method != "GET" or getattr(user, "is_auditor", False):
        return None                                      # (auditors only have Audit jobs: no clocking in)
    if request.endpoint in ("reports.punch", "reports.punch_clock"):
        return None
    if getattr(user.business, "clock_in_required", False):
        return None if clocked_in_today(user, now) else "required"
    if request.headers.get("X-CW-Soft"):                # a page fetched to open in place (or on hover): not the first page
        return None
    today = local_now(user, now).date().isoformat()
    if session.get("clock_reminded") == today:
        return None
    session["clock_reminded"] = today                   # asked once today, clocked in or not
    return None if clocked_in_today(user, now) else "hint"


@bp.app_context_processor
def _clock_reminder():
    def clock_reminder():
        try:
            return should_remind(current_user)
        except Exception:  # noqa: BLE001 - a reminder must never break a page (an error page, the database away …)
            return None
    return {"clock_reminder": clock_reminder}
