"""Small helpers used by the templates (icons, avatar colours, initials, dates)."""
import re
from datetime import datetime

from markupsafe import Markup, escape

PALETTE = ["#3b82f6", "#f97316", "#10b981", "#a855f7", "#ef4444", "#0ea5e9", "#eab308", "#ec4899", "#14b8a6", "#6366f1"]

# Inner SVG paths, drawn as 24×24 line icons in the current text colour
ICONS = {
    "filter": '<path d="M4 5h16l-6 8v5l-4 2v-7z"/>',
    # the platform menu (Businesses, Subscriptions, Personal, Blog, Subscribers, Announcements)
    "office": '<path d="M4 21V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v16"/><path d="M15 9h4a1 1 0 0 1 1 1v11"/><path d="M3 21h18"/><path d="M8 8h1M11 8h1M8 12h1M11 12h1M8 16h1M11 16h1"/>',
    "megaphone": '<path d="M3 10v4a1 1 0 0 0 1 1h2l5 4V5L6 9H4a1 1 0 0 0-1 1z"/><path d="M15 8.5a5 5 0 0 1 0 7"/><path d="M18 6a8.5 8.5 0 0 1 0 12"/>',
    "newspaper": '<path d="M4 5h12v13a2 2 0 0 0 2 2H6a2 2 0 0 1-2-2z"/><path d="M16 9h3a1 1 0 0 1 1 1v8a2 2 0 0 1-4 0"/><path d="M7 9h6M7 12h6M7 15h4"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>',
    "person_card": '<circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    "receipt": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    "chat": '<path d="M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-6l-4 4v-4H6a2 2 0 0 1-2-2z"/><path d="M8 9h8M8 12h5"/>',
    "dashboard": '<rect x="3" y="3" width="8" height="10" rx="1"/><rect x="13" y="3" width="8" height="6" rx="1"/><rect x="13" y="11" width="8" height="10" rx="1"/><rect x="3" y="15" width="8" height="6" rx="1"/>',
    "cart": '<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M3 4h3l2.5 11h10l2-8H7"/>',
    "wallet": '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M16 12.5h2M3 9.5h18"/>',
    "box": '<path d="M12 3l9 5v8l-9 5-9-5V8z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
    "people": '<circle cx="9" cy="9" r="3"/><circle cx="17" cy="10" r="2"/><path d="M3 19c0-3 3-5 6-5s6 2 6 5M16 15c3 0 5 1.5 5 4"/>',
    "calendar": '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
    "check": '<path d="M4 12l5 5L20 6"/>',
    "todo": '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    "target": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="0.5"/>',
    "note": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    "org": '<circle cx="12" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="19" r="2"/><path d="M12 7v5M6 17v-5h12v5"/>',
    "folder": '<path d="M4 6a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/>',
    "bell": '<path d="M6 17V11a6 6 0 0 1 12 0v6l2 2H4z"/><path d="M10 21h4"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon": '<path d="M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10z"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "sidebar": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
    "building": '<path d="M4 21V7l8-4 8 4v14"/><path d="M9 21v-6h6v6M8 10h.01M12 10h.01M16 10h.01"/>',
    "truck": '<path d="M3 6h11v10H3zM14 9h4l3 3v4h-7"/><circle cx="7" cy="17.5" r="1.8"/><circle cx="17" cy="17.5" r="1.8"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
    "lock": '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "eye_off": '<path d="M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c6 0 10 7 10 7a17 17 0 0 1-3.2 3.9M6.6 6.6C3.8 8.4 2 12 2 12s4 7 10 7a9.6 9.6 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "handshake": '<path d="M2 11l4-4 4 2 3-2 3 2 4-2 2 4"/><path d="M6 13l4 4 1-1M10 13l4 4 1-1M14 13l3 3 3-3M6 13l-4-2"/>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "switch": '<path d="M7 7h13l-4-4M17 17H4l4 4"/>',
    "logout": '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3"/>',
    "warn": '<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
    "sparkle": '<path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "tool": '<path d="M14 7l3-3 3 3-3 3M4 20l9-9M13 11l-2-2"/>',
    "return": '<path d="M3 7.5 12 3l9 4.5v9L12 21l-9-4.5z"/><path d="M15.5 12h-7m0 0 2.5-2.5M8.5 12l2.5 2.5"/>',
    "factory": '<path d="M3 20V10l5 3v-3l5 3v-3l5 3V4h3v16z"/><path d="M7 16h2M12 16h2M17 16h1"/>',
    "user_plus": '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-6 7-6s7 2 7 6M19 8v6M16 11h6"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.3-4.9L4 8M4 3v5h5M4 13a8 8 0 0 0 14.3 4.9L20 16M20 21v-5h-5"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "audit": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M9 12l2 2 4-4M9 17h6"/>',
    "camera": '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
    "print": '<path d="M7 9V3h10v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 14h10v7H7z"/><path d="M17 12h.01"/>',
    "qr": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3M21 14v.01M14 21h3M20 17v4M17 20h.01"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"/><path d="M12 7v5l3 2"/>',
    "cash": '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 12h.01M18 12h.01"/>',
    "chart": '<path d="M4 17l5-5 4 4 7-8"/><path d="M15 8h5v5"/>',
    "arrow_down": '<path d="M12 5v14M6 13l6 6 6-6"/>',
    "arrow_up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    "upload": '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    "phone": '<rect x="7" y="2.5" width="10" height="19" rx="2.2"/><path d="M11 18.5h2"/>',
    "laptop": '<rect x="4" y="5" width="16" height="10.5" rx="1.4"/><path d="M2 19h20"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/>',
    "download": '<path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
    "proof": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><path d="m9 14 2 2 4-4"/>',
    "rename": '<path d="M4 7V5h10v2M9 5v14M7 19h4"/><path d="M17 8v11M15 8h4M15 19h4"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "send": '<path d="M21 3 10 14"/><path d="M21 3 14 21l-4-7-7-4z"/>',
    "back": '<path d="M15 18l-6-6 6-6"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    "check_all": '<path d="M2 12l5 5L18 6M12 16l1 1L22 8"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/>',
    "survey": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M8.5 10l1.2 1.2L12 9M14 10.2h2M8.5 15l1.2 1.2L12 14M14 15.2h2"/>',
    "disk": '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
}


def icon(name, size=None, cls=""):
    """Inline SVG icon. Default 20px; a parent can resize it with Tailwind, e.g. class="[&_svg]:size-4"."""
    paths = ICONS.get(name, ICONS["sparkle"])
    px = int(size) if size else 20
    style = f' style="width:{px}px;height:{px}px"' if size else ""
    return Markup(
        f'<svg class="shrink-0 {escape(cls)}" width="{px}" height="{px}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"{style}>{paths}</svg>'
    )


def initials(name):
    words = re.sub(r"[^A-Za-z0-9 ]", " ", name or "").split()
    return ("".join(w[0] for w in words[:2]) or "?").upper()


def avatar_color(name):
    return PALETTE[sum(ord(c) for c in (name or "")) % len(PALETTE)]


AVATAR = "grid size-[30px] shrink-0 place-items-center rounded-full text-[11px] font-bold text-white"


def avatar(name, extra_class=""):
    """Round initials badge with a stable colour per name."""
    return Markup(
        f'<span class="{AVATAR} {escape(extra_class)}" style="background:{avatar_color(name)}">{escape(initials(name))}</span>'
    )


def user_avatar(user, extra_class="", name=None):
    """A person's profile picture, or their initials when they haven't set one."""
    from app.routes.business.media import photo_url

    url = photo_url(user) if user is not None else None
    label = name or (user.full_name if user is not None else "")
    if url:
        return Markup(f'<img class="{AVATAR} object-cover {escape(extra_class)}" src="{escape(url)}" alt="">')
    return avatar(label, extra_class)


# Status word -> badge tone (see .badge-* in app/assets/tailwind.css)
BADGE_TONES = {
    "active": "good", "ok": "good", "paid": "good", "sale": "good", "income": "good",
    "low": "bad", "expired": "bad", "overdue": "bad", "expense": "bad", "left": "bad",
    "pending": "warn", "expiringsoon": "warn", "soon": "warn", "onleave": "warn", "inactive": "warn",
    "invited": "brand", "new": "brand", "free": "brand", "cancelled": "bad",
    "due": "warn", "unpaid": "bad", "manual": "bad",
    "salary": "purple", "stock": "info", "property": "indigo", "fin_in": "teal", "fin_out": "teal",
    "refund": "warn", "refund_in": "warn",
}


def badge(text, status=None):
    """<span class="badge badge-good">Active</span>; the tone comes from the status word (or the text)."""
    key = str(status or text).lower().replace(" ", "")
    tone = BADGE_TONES.get(key)
    return Markup(f'<span class="badge{" badge-" + tone if tone else ""}">{escape(text)}</span>')


def pretty_date(value=None):
    """Sat, Nov 14, 2026 — in the page's language."""
    from app.utils.i18n import DAYS, current, short_date as localized

    d = value or datetime.now()
    return f"{DAYS.get(current(), DAYS['en'])[d.weekday()]}, {localized(d)}"


def money(value):
    """1250000 -> '1,250,000' (a plain number: quantities; business amounts use the |amount filter, app/utils/money.py)."""
    return f"{int(value or 0):,}"


def short_money(value):
    """1250000 -> '1.25M', 85000 -> '85K'."""
    v = int(value or 0)
    if abs(v) >= 1_000_000:
        return f"{v / 1_000_000:.2f}M".replace(".00M", "M")
    if abs(v) >= 10_000:
        return f"{v / 1000:.0f}K"
    return f"{v:,}"


def file_size(value):
    """2048 -> '2 KB', 3500000 -> '3.3 MB'."""
    v = int(value or 0)
    if v >= 1024 * 1024:
        return f"{v / 1024 / 1024:.1f} MB"
    if v >= 1024:
        return f"{v / 1024:.0f} KB"
    return f"{v} B"


def local_time(value):
    """A UTC moment as the signed-in person's local clock time: 14:05."""
    from flask_login import current_user

    from app.models.mixins import as_utc
    from app.utils.timezones import local_now

    return local_now(current_user, as_utc(value)).strftime("%H:%M") if value else ""        # (SQLite: no zone = UTC)


def short_date(value):
    """Nov 14, 2026 — in the page's language (14 nov. 2026 …), app/utils/i18n.py."""
    from app.utils.i18n import short_date as localized

    return localized(value)


def time_ago(value, now=None):
    """'just now', '5 min ago', '3 h ago', 'Yesterday', 'Nov 3' (dates stored in UTC)."""
    from datetime import timezone

    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    seconds = (now - value).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    if (now.date() - value.date()).days == 1:        # the day before, by the date: Saturday is never "Yesterday" on Monday
        return "Yesterday"
    return f"{value:%b} {value.day}"


def register(app):
    app.jinja_env.globals.update(icon=icon, avatar=avatar, avatar_color=avatar_color, badge=badge, user_avatar=user_avatar)
    app.jinja_env.filters["initials"] = initials
    from jinja2 import pass_context
    # pass_context: else a filter on a constant is worked out once, in the first page's language
    app.jinja_env.filters["pretty_date"] = pass_context(lambda ctx, value=None: pretty_date(value))
    app.jinja_env.filters["money"] = money
    app.jinja_env.filters["short_money"] = short_money
    app.jinja_env.filters["short_date"] = short_date
    app.jinja_env.filters["file_size"] = file_size
    app.jinja_env.filters["time_ago"] = time_ago
    app.jinja_env.filters["local_time"] = local_time

    from app.utils.phone import format_phone
    app.jinja_env.filters["phone"] = format_phone
    from app.models.business.payroll import period_label
    app.jinja_env.filters["period_label"] = period_label
