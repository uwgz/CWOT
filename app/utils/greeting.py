"""The line above the dashboard that changes with the time of day ("Night owl mode, Patrick."), on the business
dashboard (website and Windows app) and the personal dashboard. It goes by the business's time zone (a personal user's:
their own), and stays the same all day, so it doesn't change on every reload."""
from datetime import datetime, timedelta, timezone

from app.utils.timezones import DEFAULT, name_for, valid, zone

# from this hour: (part of the day, sun or moon)
PARTS = [(0, "late", "moon"), (5, "dawn", "sun"), (8, "morning", "sun"), (12, "midday", "sun"),
         (14, "afternoon", "sun"), (17, "evening", "moon"), (21, "night", "moon")]

LINES = {
    "dawn": ["Early start, {name}. The numbers are waiting.", "Up before the shop opens.", "First coffee, first count.",
             "The early bird checks the books."],
    "morning": ["Good morning, {name}.", "Good morning. Let's count well today.", "A fresh day, a clean ledger.",
                "Morning. What's moving today?", "Doors open, numbers ready."],
    "midday": ["Lunch break, quick check-in.", "Halfway through the day, {name}.", "Midday. How are orders looking?"],
    "afternoon": ["Good afternoon, {name}.", "Afternoon push.", "The busy hours.", "Steady afternoon, steady numbers."],
    "evening": ["Good evening, {name}.", "Time to close the day.", "Evening. Let's see how today went.",
                "Wrapping up the day.", "Closing time is counting time."],
    "night": ["Night owl mode, {name}.", "Burning the midnight oil.", "Quiet hours, clear numbers.",
              "Late night, last check."],
    "late": ["Still awake, {name}? The books can wait.", "Midnight accountant.",
             "The city sleeps, the numbers don't.", "Up late. Don't forget to rest."],
}

# a day of the week (Monday = 0) or the month's last day, in these parts of the day
SPECIAL = [(lambda d: d.weekday() == 0, ("dawn", "morning"), "New week, new numbers."),
           (lambda d: d.weekday() == 4, ("afternoon", "evening"), "Friday. Finish strong."),
           (lambda d: (d + timedelta(days=1)).day == 1, ("evening", "night"), "Last day of the month. Time to close the books.")]


def _zone_name(user):
    if getattr(user, "business", None) is not None:
        return name_for(user)
    own = getattr(user, "zone", None)
    return own if own and valid(own) else DEFAULT


def first_name(user):
    if hasattr(user, "first_name"):
        return user.first_name
    name = (getattr(user, "name", "") or "").split()
    return name[0] if name else ""


def greeting(user, now=None):
    """{"line": "Night owl mode, {name}.", "name": "Patrick", "part": "night", "icon": "moon", "text": the line in the
    page's language with the name filled in}. The Windows app translates "line" itself, with t()."""
    local = (now or datetime.now(timezone.utc)).astimezone(zone(_zone_name(user)))
    part, icon = next((p, i) for h, p, i in reversed(PARTS) if local.hour >= h)
    line = next((text for test, parts, text in SPECIAL if part in parts and test(local.date())), None)
    if line is None:
        choices = LINES[part]
        line = choices[(local.timetuple().tm_yday + local.year) % len(choices)]
    name = first_name(user)
    return {"line": line, "name": name, "part": part, "icon": icon, "text": _translated(line, name)}


def _translated(line, name):
    try:
        from app.utils.i18n import translate

        return translate(line, name=name)
    except RuntimeError:                                   # outside a request (tests): English
        return line.format(name=name)
