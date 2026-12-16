import secrets
from urllib.parse import urlparse

_SETS = ("ABCDEFGHJKLMNPQRSTUVWXYZ", "abcdefghijkmnpqrstuvwxyz", "23456789", "!@#$%&*?")


def generate_temp_password(length=12):
    """Random temporary password with at least one of each character type (no look-alike characters)."""
    chars = [secrets.choice(s) for s in _SETS]
    pool = "".join(_SETS)
    chars += [secrets.choice(pool) for _ in range(max(length, 8) - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def password_problems(password):
    """Return a list of reasons the password is too weak (empty list = fine)."""
    problems = []
    if len(password or "") < 8:
        problems.append("at least 8 characters")
    if not any(c.isalpha() for c in password or ""):
        problems.append("a letter")
    if not any(c.isdigit() for c in password or ""):
        problems.append("a number")
    return problems


def safe_next_url(target):
    """Only allow redirects to paths on this site (blocks //evil.com and https://evil.com)."""
    if not target:
        return None
    if "\\" in target or any(ord(ch) < 32 for ch in target):   # browsers read /\evil.com as //evil.com
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def current_link(link, prefix):
    """A saved notification link as a site address: links to other sites are refused (None), links without a part
    prefix (/firm, /private, /altar) get `prefix`."""
    from config import BUSINESS_PREFIX, PERSONAL_PREFIX, PLATFORM_PREFIX

    if not link or not link.startswith("/") or link.startswith("//") or "\\" in link:
        return None
    if any(link == p or link.startswith(p + "/") for p in (BUSINESS_PREFIX, PERSONAL_PREFIX, PLATFORM_PREFIX)):
        return link
    return prefix + link


def cron_allowed(request):
    """True for a scheduled job carrying "Authorization: Bearer <CRON_SECRET>" (Vercel Cron Jobs send exactly
    that when CRON_SECRET is set). Without CRON_SECRET nothing is allowed."""
    import hmac
    import os

    secret = os.environ.get("CRON_SECRET", "")
    sent = request.headers.get("Authorization", "")
    return bool(secret) and hmac.compare_digest(sent.encode(), f"Bearer {secret}".encode())


_DUMMY_HASH = None


def slow_no_account(password):
    """Check a password against a made-up hash, so "no such account" takes as long as "wrong password" and
    nobody can tell from the time which usernames or emails exist."""
    global _DUMMY_HASH
    from werkzeug.security import check_password_hash, generate_password_hash

    if _DUMMY_HASH is None:
        _DUMMY_HASH = generate_password_hash("no-such-account")
    check_password_hash(_DUMMY_HASH, password or "")
