"""Punch → Timesheet: a week of 7 days (‹ › moves a week), each day's hours, and the chosen day person by person.
Administrators see everyone and can set a forgotten clock-out or delete a clock-in; everyone else sees only themselves.
Time worked is punch-in to punch-out only. A stretch still open today counts up to now; one left open from an earlier
day ("No clock-out") counts nothing until an administrator sets it."""
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import joinedload

from app.models import Attendance, Role
from app.routes.business.reports.punch import _out_range, hours_label
from app.utils.tenant import for_business
from app.utils.timezones import local_now

WEEK = 7


def day_from(text):
    try:
        return datetime.strptime(text or "", "%Y-%m-%d").date()
    except ValueError:
        return None


def _week_label(first, last):
    if first.year != last.year:
        return f"{first:%d %b %Y} – {last:%d %b %Y}"
    if first.month != last.month:
        return f"{first:%d %b} – {last:%d %b %Y}"
    return f"{first:%d} – {last:%d %b %Y}"


def short_hours(seconds):
    """8h05 · 45m: for the narrow day boxes"""
    h, m = divmod(int(seconds or 0) // 60, 60)
    return f"{h}h{m:02d}" if h else f"{m}m"


def _person(a):
    return {"name": a.user.full_name if a.user else a.user_name, "username": a.user.username if a.user else "",
            "role": Role.LABELS.get(a.user.role, "") if a.user else "Account removed"}


def today_summary(viewer, now=None):
    """The tiles above the table. Administrators: the team today. Everyone else: their own day."""
    now = now or datetime.now(timezone.utc)
    today = local_now(viewer, now).date()
    q = for_business(Attendance, viewer.business_id).filter(Attendance.day == today)
    if not viewer.has_role(Role.ADMIN):
        rows = q.filter(Attendance.user_id == viewer.id).order_by(Attendance.clock_in).all()
        working = any(r.is_open for r in rows)
        return {"team": False, "first": rows[0].clock_in if rows else None, "working": working,
                "last": None if working or not rows else max(r.clock_out for r in rows),
                "total": hours_label(sum(r.seconds(now) for r in rows)), "times": len(rows)}
    people = {}
    for r in q:
        people.setdefault(r.user_id or r.user_name, []).append(r)
    open_now = sum(1 for rows in people.values() if any(r.is_open for r in rows))
    return {"team": True, "clocked_in": len(people), "working": open_now, "clocked_out": len(people) - open_now,
            "total": hours_label(sum(r.seconds(now) for rows in people.values() for r in rows))}


def timesheet(viewer, end=None, day=None, now=None):
    now = now or datetime.now(timezone.utc)
    everyone = viewer.has_role(Role.ADMIN)
    today = local_now(viewer, now).date()
    if end is None and day:                               # a day alone: the week that shows it
        end = today if day > today - timedelta(days=WEEK) else day
    end = min(end or today, today)
    first = end - timedelta(days=WEEK - 1)
    days = [first + timedelta(days=i) for i in range(WEEK)]
    day = day if day and first <= day <= end else end

    q = (for_business(Attendance, viewer.business_id).options(joinedload(Attendance.user))
         .filter(Attendance.day >= first, Attendance.day <= end))
    if not everyone:
        q = q.filter(Attendance.user_id == viewer.id)

    per_day = {d: 0 for d in days}
    missing_on, people_on, week, chosen = set(), {d: set() for d in days}, {}, {}
    for a in q.order_by(Attendance.clock_in):
        key = a.user_id or f"~{a.user_name}"
        missing = a.is_open and a.day != today
        seconds = 0 if missing else a.seconds(now)
        per_day[a.day] += seconds
        people_on[a.day].add(key)
        if missing:
            missing_on.add(a.day)
        w = week.setdefault(key, {**_person(a), "days": {d: 0 for d in days}})
        w["days"][a.day] += seconds
        if a.day != day:
            continue
        p = chosen.setdefault(key, {**_person(a), "stretches": [], "seconds": 0})
        p["seconds"] += seconds
        p["stretches"].append({"id": a.id, "in": a.clock_in, "out": a.clock_out, "set_by": a.clock_out_by or "",
                               "status": "missing" if missing else ("working" if a.is_open else "done"),
                               "time": "" if missing else hours_label(seconds),
                               **(_out_range(viewer, a, now) if missing else {})})

    rows = []
    for p in chosen.values():
        kinds = {s["status"] for s in p["stretches"]}
        status = "missing" if "missing" in kinds else ("working" if "working" in kinds else "done")
        rows.append({**p, "status": status, "hours": hours_label(p["seconds"]), "times": len(p["stretches"])})
    rows.sort(key=lambda r: (r["status"] != "working", -r["seconds"], r["name"].lower()))

    top = max(per_day.values()) or 1
    return {
        "everyone": everyone, "day": day, "end": end, "first": first, "label": _week_label(first, end),
        "prev": first - timedelta(days=1), "next": min(end + timedelta(days=WEEK), today) if end < today else None,
        "this_week": end == today, "total": hours_label(sum(per_day.values())),
        "days": [{"day": d, "hours": hours_label(per_day[d]) if per_day[d] else "",
                  "short": short_hours(per_day[d]) if per_day[d] else "", "share": round(per_day[d] / top * 100),
                  "missing": d in missing_on, "people": len(people_on[d]), "today": d == today} for d in days],
        "rows": rows, "day_total": hours_label(sum(r["seconds"] for r in rows)),
        "week": sorted(({"name": w["name"], "role": w["role"],
                         "days": [hours_label(s) if s else "" for s in w["days"].values()],
                         "total": hours_label(sum(w["days"].values())), "seconds": sum(w["days"].values())}
                        for w in week.values()), key=lambda w: (-w["seconds"], w["name"].lower())) if everyone else [],
    }
