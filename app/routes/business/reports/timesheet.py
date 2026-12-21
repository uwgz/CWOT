"""Timesheet (Reports → Punch, administrators): each person's day from their clock-ins, the hours between clocking in
and clocking out, when (a timeline of the day), and the 7 days up to it. Time worked is punch-in to punch-out only:
whether people are at work in between is for their team lead or manager, not the app.
A stretch still open today counts up to now; one left open from an earlier day ("No clock-out") counts nothing."""
from datetime import datetime, time, timedelta, timezone

from sqlalchemy.orm import joinedload

from app.models import Attendance, Role
from app.models.mixins import as_utc
from app.routes.business.reports.punch import _out_range, hours_label
from app.utils.tenant import for_business
from app.utils.timezones import local_now, name_for, zone

WEEK = 7


def day_from(text):
    try:
        return datetime.strptime(text or "", "%Y-%m-%d").date()
    except ValueError:
        return None


def timesheet(viewer, day=None, now=None):
    now = now or datetime.now(timezone.utc)
    today = local_now(viewer, now).date()
    day = min(day or today, today)
    first = day - timedelta(days=WEEK - 1)
    tz = zone(name_for(viewer))
    start = datetime.combine(day, time(), tz)
    length = (datetime.combine(day + timedelta(days=1), time(), tz) - start).total_seconds()   # 23–25 h

    def share(moment):
        return min(100.0, max(0.0, (moment - start).total_seconds() / length * 100))

    people = {}
    for a in (for_business(Attendance, viewer.business_id).options(joinedload(Attendance.user))
              .filter(Attendance.day >= first, Attendance.day <= day).order_by(Attendance.clock_in)):
        key = a.user_id or f"~{a.user_name}"
        p = people.setdefault(key, {
            "name": a.user.full_name if a.user else a.user_name, "username": a.user.username if a.user else "",
            "role": Role.LABELS.get(a.user.role, "") if a.user else "Account removed", "days": {}, "today": []})
        missing = a.is_open and a.day != today
        p["days"][a.day] = p["days"].get(a.day, 0) + (0 if missing else a.seconds(now))
        if a.day == day:
            p["today"].append((a, missing))

    rows, week, total = [], [], 0
    week_days = [first + timedelta(days=i) for i in range(WEEK)]
    for p in people.values():
        per_day = [p["days"].get(d, 0) for d in week_days]
        if any(per_day):
            week.append({"name": p["name"], "days": [hours_label(s) if s else "" for s in per_day],
                         "total": hours_label(sum(per_day)), "seconds": sum(per_day)})
        if not p["today"]:
            continue
        stretches = p["today"]
        seconds = p["days"].get(day, 0)
        total += seconds
        last, last_missing = stretches[-1]
        status = "missing" if last_missing else ("working" if last.is_open else "done")
        bars = []
        for a, missing in stretches:
            begin = as_utc(a.clock_in)
            end = as_utc(a.clock_out) if a.clock_out else (begin if missing else now)
            left = share(begin)
            bars.append({"left": round(left, 2), "width": round(max(0.6, share(end) - left), 2),
                         "kind": "missing" if missing else ("open" if a.is_open else "done")})
        rows.append({"name": p["name"], "username": p["username"], "role": p["role"],
                     "first": stretches[0][0].clock_in, "last": last.clock_out, "status": status,
                     "times": len(stretches), "hours": hours_label(seconds), "seconds": seconds, "bars": bars,
                     "id": last.id, **(_out_range(viewer, last, now) if status == "missing" else {})})
    rows.sort(key=lambda r: (-r["seconds"], r["name"].lower()))
    week.sort(key=lambda w: (-w["seconds"], w["name"].lower()))
    return {"day": day, "today": day == today, "latest": today, "prev": day - timedelta(days=1),
            "next": day + timedelta(days=1) if day < today else None, "rows": rows, "total": hours_label(total),
            "working": sum(1 for r in rows if r["status"] == "working"), "week_days": week_days, "week": week}
