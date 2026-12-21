"""Time zones. A business has one, set by its administrator (Business.timezone): its records are dated and its
clocks shown in it; until it is set, the browser's. A personal user's is their browser's (PersonalUser.timezone)."""
import re
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

DEFAULT = "Africa/Kigali"
# Shown first in the list: where most CountWellOne businesses are
COMMON = ["Africa/Kigali", "Africa/Kampala", "Africa/Nairobi", "Africa/Dar_es_Salaam", "Africa/Bujumbura",
          "Africa/Lubumbashi", "Africa/Kinshasa", "Africa/Lagos", "Africa/Johannesburg", "Europe/London",
          "Europe/Paris", "America/New_York", "America/Chicago", "America/Edmonton", "America/Los_Angeles"]


def valid(name):
    # only zone-shaped names reach ZoneInfo: on Windows, a name like "<script>" makes it fail opening a file
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+)*", name):
        return False
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, TypeError, OSError):
        return False


def zone(name):
    """ZoneInfo for the name; the default one when it's empty or unknown."""
    try:
        return ZoneInfo(name or DEFAULT)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return ZoneInfo(DEFAULT)


def browser_zone():
    """The time zone the browser said it is in (the cw_tz cookie, _app_head.html), or None."""
    try:
        from flask import has_request_context, request
    except ImportError:                                   # (pragma: no cover)
        return None
    if not has_request_context():
        return None
    name = (request.cookies.get("cw_tz") or request.headers.get("X-CW-TZ") or "")[:64]   # (header: the Windows app)
    return name if name and valid(name) else None


def business_zone(business):
    """The business's time zone: the one its administrator set (one for everyone: records are dated in it), else
    the browser's until it is set. None when neither is known."""
    name = getattr(business, "timezone", None)
    return name if name and valid(name) else browser_zone()


def name_for(user):
    """The time zone a business user's clock is shown in: the business's."""
    return business_zone(getattr(user, "business", None)) or DEFAULT


def local_now(user, now=None):
    return (now or datetime.now(timezone.utc)).astimezone(zone(name_for(user)))


def _signed_in():
    try:
        from flask import has_request_context
        from flask_login import current_user
    except ImportError:                                   # (pragma: no cover)
        return None
    return current_user if has_request_context() and getattr(current_user, "is_authenticated", False) else None


def _day(name, now):
    from datetime import date

    if not name:                                          # nothing known: the server's own date
        return date.today() if now is None else now.astimezone().date()
    return (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(name)).date()


def personal_today(user=None, now=None):
    """Today in a personal user's own time zone (the browser's): at 8 PM in Edmonton it is still that day, even
    though it is already tomorrow in UTC. Without a user: the one signed in."""
    if user is None:
        user = _signed_in()
        user = user if getattr(user, "kind", "") == "personal" else None
    name = getattr(user, "zone", None)
    return _day(name if name and valid(name) else None, now)


def business_today(business=None, now=None):
    """Today for a business, in its time zone: a sale at 1 AM in Kigali is dated that day, not the day before (UTC).
    Without a business: the signed-in person's."""
    if business is None:
        user = _signed_in()
        business = getattr(user, "business", None) if getattr(user, "kind", "") == "business" else None
    return _day(business_zone(business), now)


def local_today(now=None):
    """Today for whoever is signed in: a personal user's own day, a business's day; else the server's."""
    user = _signed_in()
    if getattr(user, "kind", "") == "personal":
        return personal_today(user, now)
    return business_today(None, now)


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
