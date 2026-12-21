"""Searching lists in the database (Orders, Finance, Purchases, Partners …): every word typed must appear, in any
order, in at least one of the columns; letter case is ignored and % or _ are only letters. "black ibirahure" finds
"Ibirahure Black"; "79,350" and "79350" are the same."""
from sqlalchemy import and_, or_

SEARCH_TEXT_LIMIT = 80


def clean_search_text(text):
    """What was typed in a search box, trimmed and kept short."""
    return (text or "").strip()[:SEARCH_TEXT_LIMIT]


def words(text):
    """The words of a search, at most 8, without thousands separators: ["ibirahure", "black"]."""
    out = []
    for w in (text or "").replace(",", "").split():
        w = w.strip()
        if w and w.lower() not in out:
            out.append(w.lower())
    return out[:8]


def _like(word):
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def matching(text, *columns):
    """A filter: every word of `text` in one of `columns` (None when nothing was typed)."""
    found = words(text)
    if not found:
        return None
    return and_(*[or_(*[col.ilike(_like(w), escape="\\") for col in columns]) for w in found])
