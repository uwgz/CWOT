"""Time zones: each person's own (User.timezone), else their business's (Business.timezone), else DEFAULT.
Used for the work-report reminders at 10 PM in the person's own time."""
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

DEFAULT = "Africa/Kigali"
# Shown first in the list: where most CountWell One businesses are
COMMON = ["Africa/Kigali", "Africa/Kampala", "Africa/Nairobi", "Africa/Dar_es_Salaam", "Africa/Bujumbura",
          "Africa/Lubumbashi", "Africa/Kinshasa", "Africa/Lagos", "Africa/Johannesburg", "Europe/London",
          "Europe/Paris", "America/New_York", "America/Chicago", "America/Edmonton", "America/Los_Angeles"]


def valid(name):
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return False


def zone(name):
    """ZoneInfo for the name; the default one when it's empty or unknown."""
    try:
        return ZoneInfo(name or DEFAULT)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return ZoneInfo(DEFAULT)


def name_for(user):
    """The time zone a business user's day is counted in."""
    business = getattr(user, "business", None)
    return getattr(user, "timezone", None) or getattr(business, "timezone", None) or DEFAULT


def local_now(user, now=None):
    return (now or datetime.now(timezone.utc)).astimezone(zone(name_for(user)))


def _offset(name, now):
    minutes = int(now.astimezone(zone(name)).utcoffset().total_seconds() // 60)
    sign = "+" if minutes >= 0 else "−"
    return f"UTC{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


@lru_cache(maxsize=1)
def _all_names():
    names = {n for n in available_timezones() if "/" in n and not n.startswith(("Etc/", "SystemV/", "US/", "posix/", "right/"))}
    return sorted(names or set(COMMON))


def choices(now=None):
    """[(name, "Africa/Kigali (UTC+02:00)")]: the common ones first, then every other, A to Z."""
    now = now or datetime.now(timezone.utc)
    rest = [n for n in _all_names() if n not in COMMON]
    return [(n, f"{n.replace('_', ' ')} ({_offset(n, now)})") for n in COMMON + rest]
