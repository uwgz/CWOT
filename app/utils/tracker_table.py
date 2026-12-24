"""Trackers: items × periods with + or − amounts and column totals (Personal Goals, business Reports; the page is
public/static/js/tracker.js). This checks what the page saves:

    {"columns": [{"id": "c1", "key": "A", "title": "January 2026", "width": 150, "note": "…"}, …],
     "rows":    [{"id": "r1", "key": 1, "label": "Business 1", "cells": {"c1": 500000, "c2": -200000}, "note": "…"}, …],
     "sort":    {"by": "c1" | "total" | "", "first": "plus" | "minus" | ""},
     "seq":     {"col": 2, "row": 1},
     "item_width": 220, "total_width": 130}

Whole cents; addressed by a random code."""
import re
import secrets
from app.utils.timezones import local_today

MAX_TRACKERS = 50
MAX_ROWS = 300
MAX_COLUMNS = 240             # 20 years of months
MAX_CENTS = 10 ** 17
ID_RE = re.compile(r"^[a-z0-9]{1,12}$")
TITLE_MAX = 80                # a column's name (wraps onto more lines on the page)
LABEL_MAX = 120               # an item's name
NOTE_MAX = 4000               # an explanation of a column or an item (shown under the table)
CODE_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
LIMITS = {"rows": MAX_ROWS, "columns": MAX_COLUMNS}


class TrackerError(Exception):
    pass


def new_code():
    return "".join(secrets.choice(CODE_LETTERS) for _ in range(10))


def month_title(day=None):
    day = day or local_today()
    return f"{MONTHS[day.month - 1]} {day.year}"


def blank():
    """A new tracker: this month as the first column and one empty item."""
    return {"columns": [{"id": "c1", "key": "A", "title": month_title()}],
            "rows": [{"id": "r1", "key": 1, "label": "", "cells": {}}],
            "sort": {"by": "", "first": ""}, "seq": {"col": 1, "row": 1}}


def clean_title(title):
    title = " ".join(str(title or "").split())[:80]
    if not title:
        raise TrackerError("Give the tracker a name, e.g. My businesses 2026.")
    return title


def _id(value, prefix, taken):
    value = str(value or "").lower()
    if ID_RE.match(value) and value not in taken:
        return value
    n = 1
    while f"{prefix}{n}" in taken:
        n += 1
    return f"{prefix}{n}"


def letters(n):
    """1 -> 'A', 26 -> 'Z', 27 -> 'AA' (like spreadsheet columns)."""
    out = ""
    while n > 0:
        n, rest = divmod(n - 1, 26)
        out = chr(65 + rest) + out
    return out


def letter_number(text):
    """'A' -> 1, 'AA' -> 27; 0 when it isn't letters."""
    n = 0
    for ch in str(text or ""):
        if not "A" <= ch <= "Z":
            return 0
        n = n * 26 + ord(ch) - 64
    return n


def _width(value, low=70, high=800):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return min(max(value, low), high)


def _note(value):
    return str(value or "").replace("\r\n", "\n").strip()[:NOTE_MAX]


def clean(raw):
    """The page's table, checked (TrackerError). Column letters and item numbers are kept for life (seq)."""
    if not isinstance(raw, dict):
        raise TrackerError("Something went wrong. Reload the page.")
    seq = raw.get("seq") if isinstance(raw.get("seq"), dict) else {}
    seq_col = max(int(seq.get("col") or 0) if str(seq.get("col") or "0").isdigit() else 0, 0)
    seq_row = max(int(seq.get("row") or 0) if str(seq.get("row") or "0").isdigit() else 0, 0)

    columns, cids, renamed, keys = [], set(), {}, set()
    for c in (raw.get("columns") or [])[:MAX_COLUMNS + 1]:
        if not isinstance(c, dict):
            continue
        cid = _id(c.get("id"), "c", cids)
        renamed.setdefault(str(c.get("id")), cid)     # a repeated id: its amounts stay with the first column
        cids.add(cid)
        n = letter_number(c.get("key"))
        if not n or n in keys or n > 18278:          # missing, repeated or past ZZZ: a new letter
            seq_col += 1
            n = seq_col
        keys.add(n)
        seq_col = max(seq_col, n)
        column = {"id": cid, "key": letters(n), "title": " ".join(str(c.get("title") or "").split())[:TITLE_MAX]}
        width = _width(c.get("width"))
        if width:
            column["width"] = width
        note = _note(c.get("note"))
        if note:
            column["note"] = note
        columns.append(column)
    if len(columns) > MAX_COLUMNS:
        raise TrackerError(f"A tracker can have at most {MAX_COLUMNS} columns. Start a new tracker for the next years.")

    rows, rids, numbers = [], set(), set()
    for r in (raw.get("rows") or [])[:MAX_ROWS + 1]:
        if not isinstance(r, dict):
            continue
        rid = _id(r.get("id"), "r", rids)
        rids.add(rid)
        cells = {}
        for key, value in (r.get("cells") or {}).items() if isinstance(r.get("cells"), dict) else []:
            cid = renamed.get(str(key))
            if cid is None or value in (None, ""):
                continue
            try:
                cents = int(value)
            except (TypeError, ValueError):
                raise TrackerError("An amount could not be read. Reload the page.")
            if abs(cents) >= MAX_CENTS:
                raise TrackerError("An amount is too large.")
            if cents:
                cells[cid] = cents
        try:
            n = int(r.get("key"))
        except (TypeError, ValueError):
            n = 0
        if n < 1 or n in numbers or n > 1_000_000:
            seq_row += 1
            n = seq_row
        numbers.add(n)
        seq_row = max(seq_row, n)
        row = {"id": rid, "key": n, "label": " ".join(str(r.get("label") or "").split())[:LABEL_MAX], "cells": cells}
        note = _note(r.get("note"))
        if note:
            row["note"] = note
        rows.append(row)
    if len(rows) > MAX_ROWS:
        raise TrackerError(f"A tracker can have at most {MAX_ROWS} items.")

    sort = raw.get("sort") if isinstance(raw.get("sort"), dict) else {}
    by = sort.get("by") if sort.get("by") == "total" or sort.get("by") in cids else ""
    first = sort.get("first") if sort.get("first") in ("plus", "minus") else ""
    out = {"columns": columns, "rows": rows, "sort": {"by": by if first else "", "first": first if by else ""},
           "seq": {"col": seq_col, "row": seq_row}}
    for name in ("item_width", "total_width"):
        width = _width(raw.get(name))
        if width:
            out[name] = width
    return out


def column_total(data, cid):
    return sum(int((r.get("cells") or {}).get(cid) or 0) for r in (data or {}).get("rows") or [])


CARD_BARS = 8                     # columns shown as small bars on a tracker's card (the latest ones)


def card(code, title, data):
    """For a list of trackers: size, the last column with its total (in major units) and its change from the one
    before, and the latest columns' totals as small bars (height in %, a minus hangs below the line)."""
    columns, rows = (data or {}).get("columns") or [], (data or {}).get("rows") or []
    totals = [(c, column_total(data, c["id"])) for c in columns]
    last = totals[-1] if totals else None
    total = last[1] if last else 0
    change = total - totals[-2][1] if len(totals) > 1 else None
    shown = totals[-CARD_BARS:]
    top = max((abs(v) for _, v in shown), default=0) or 1
    return {"code": code, "title": title, "items": sum(1 for r in rows if r.get("label") or r.get("cells")),
            "columns": len(columns), "last_title": last[0]["title"] if last else "", "last_total": total / 100,
            "last_total_text": show(total),
            "change": None if change is None else change / 100, "change_text": "" if change is None else show(change),
            "bars": [{"title": c["title"] or c.get("key", ""), "h": round(abs(v) / top * 100), "minus": v < 0} for c, v in shown]}


def show(cents):
    """500000 -> '+5,000'; -12550 -> '-125.50'; 0 -> '0' (like the page shows it)."""
    if not cents:
        return "0"
    whole = abs(cents) % 100 == 0
    text = f"{abs(cents) / 100:,.0f}" if whole else f"{abs(cents) / 100:,.2f}"
    return ("+" if cents > 0 else "-") + text
