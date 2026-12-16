"""Journal rules: entries are rich text (bold, colours, lists …), cleaned of anything unsafe before saving."""
from app.extensions import db
from app.models import PersonalJournalEntry as JournalEntry
from app.utils.rich_text import MAX_HTML_LENGTH, body_to_text, plain_text, sanitize_html


class JournalError(ValueError):
    pass


def save_entry(entry, *, title, body, mood):
    """Fill an entry (new or existing) and commit."""
    body_html = sanitize_html(body or "")
    if not plain_text(body_html):
        raise JournalError("Title, entry text, and mood are required.")
    if len(body_html) > MAX_HTML_LENGTH:
        raise JournalError("This entry is too long. Please shorten it or split it into two entries.")
    entry.title, entry.body, entry.mood = title, body_html, mood
    if entry.id is None:
        db.session.add(entry)
    db.session.commit()


def delete_entry(entry):
    db.session.delete(entry)
    db.session.commit()


def entries_page(user, q=""):
    """(entries to show, {date: how many entries}) — the calendar dots don't follow the search."""
    everything = JournalEntry.query.filter_by(user_id=user.id).order_by(JournalEntry.created_at.desc()).all()
    per_day = {}
    for e in everything:
        key = e.created_at.strftime("%Y-%m-%d")
        per_day[key] = per_day.get(key, 0) + 1
    if not q:
        return everything, per_day
    # Search the visible text only, so typing "span" or "bold" does not match the formatting markup.
    needle = q.casefold()
    return [e for e in everything if needle in e.title.casefold() or needle in body_to_text(e.body).casefold()], per_day
