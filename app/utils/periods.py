"""Date ranges used by the Sales, Finance and Reports pages."""
from datetime import date, timedelta
from app.utils.timezones import local_today

PERIODS = [("this_month", "This month"), ("last_month", "Last month"), ("this_year", "This year"), ("all", "All time")]


def month_start(d):
    return d.replace(day=1)


def next_month_start(d):
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def prev_month_start(d):
    return (d.replace(day=1) - timedelta(days=1)).replace(day=1)


def same_days_last_month(today):
    """The part of last month matching this month so far (Dec 1–7 → Nov 1–7). Returns (start, end_exclusive)."""
    start = prev_month_start(today)
    return start, min(start + timedelta(days=today.day), month_start(today))


def period_range(key, today=None):
    """Returns (start, end_exclusive, label). (None, None, ...) means no date limit."""
    today = today or local_today()
    if key == "last_month":
        start = prev_month_start(today)
        return start, month_start(today), f"{start:%B %Y}"
    if key == "this_year":
        return date(today.year, 1, 1), date(today.year + 1, 1, 1), str(today.year)
    if key == "all":
        return None, None, "All time"
    start = month_start(today)
    return start, next_month_start(today), f"{start:%B %Y}"


# Finance, Orders and Stock: the same choices as the Dashboard (today, yesterday, the last 7 … 365 days with today,
# or all time); 30 days when nothing is chosen
DAY_PERIODS = [("1", "Today"), ("yesterday", "Yesterday"), ("7", "7 days"), ("15", "15 days"), ("30", "30 days"), ("90", "90 days"), ("120", "120 days"),
               ("180", "180 days"), ("365", "365 days"), ("all", "All time")]
DEFAULT_DAYS = "30"


def day_period(key, default=DEFAULT_DAYS):
    """The key asked for if it is one of DAY_PERIODS, else the default (old links such as this_month too)."""
    return key if key in dict(DAY_PERIODS) else default


def day_range(key, today=None, default=DEFAULT_DAYS):
    """(start, end_exclusive, label) for the last N days, today included; (None, None, "All time") for all."""
    today = today or local_today()
    key = day_period(key, default)
    if key == "all":
        return None, None, "All time"
    if key == "1":
        return today, today + timedelta(days=1), f"Today, {today:%b} {today.day}, {today.year}"
    if key == "yesterday":
        day = today - timedelta(days=1)
        return day, today, f"Yesterday, {day:%b} {day.day}, {day.year}"
    start = today - timedelta(days=int(key) - 1)
    since = f"{start:%b} {start.day}" + (f", {start.year}" if start.year != today.year else "")
    return start, today + timedelta(days=1), f"{since} – {today:%b} {today.day}, {today.year}"
