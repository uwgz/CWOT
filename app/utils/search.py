"""Searching in CountWellOne, the same on the website and in the Windows app.

Lists in the database (Orders, Finance, Purchases, Customers …): every word typed must appear, in any order, in at
least one of the columns; letter case is ignored and % or _ are only letters. "black ibirahure" finds "Ibirahure
Black"; "79,350" and "79350" are the same. When nothing matches, the same search runs again forgiving typos
("cemnt" finds "Cement 50kg"), and the page says it shows close matches.

Typos are measured with trigrams, as PostgreSQL's pg_trgm does: each word cut into 3-letter pieces ("cem", "eme",
"men" …), two texts compared by the pieces they share. PostgreSQL does it with the pg_trgm extension (and its GIN
indexes keep "contains" searches fast on big tables: indexes.sql); SQLite (tests, a laptop) gets the same functions
from here. public/static/js/app.js (Countwell.find) and desktop/app/src/format.ts (matches) do it in the page.

looks_alike() is the Buy stock check: a new item named like one already in stock (stock/routes.py)."""
import re
import unicodedata
from functools import lru_cache

from sqlalchemy import and_, event, func, or_, text
from sqlalchemy.engine import Engine

SEARCH_TEXT_LIMIT = 80
CLOSE_WORD = 0.5                # a typed word is close to a column (pg_trgm word_similarity)
ALIKE = 0.45                    # two product names look alike …
ALIKE_OTHER_SIZE = 0.8          # … when their numbers differ (Cement 25kg / Cement 50kg) they must be much closer
UNITS = r"kg|g|l|ml|m|cm|mm|pcs|pc|in|inch|ft"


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


def matching(text, *columns, close=False):
    """A filter: every word of `text` in one of `columns` (None when nothing was typed). close=True also lets a
    word of 4 letters or more be a near miss ("cemnt" → "Cement 50kg"): the second try when nothing matched."""
    found = words(text)
    if not found:
        return None

    def one(w, col):
        hit = col.ilike(_like(w), escape="\\")
        if close and len(w) >= 4:
            hit = hit | (func.word_similarity(w, func.coalesce(col, "")) >= CLOSE_WORD)
        return hit

    return and_(*[or_(*[one(w, col) for col in columns]) for w in found])


def search(query, text, *columns, limit=None):
    """query filtered by `text` over columns: (rows, close). Nothing found → the typo-forgiving try, close=True."""
    filtered = query.filter(matching(text, *columns))
    rows = (filtered.limit(limit) if limit else filtered).all()
    if rows or not trigrams_ready() or not any(len(w) >= 4 for w in words(text)):
        return rows, False
    near = query.filter(matching(text, *columns, close=True))
    return (near.limit(limit) if limit else near).all(), True


# ---------------------------------------------------------------- trigrams (as pg_trgm), for SQLite and Buy stock
def plain(value):
    """Lower case, no accents, 79,350 → 79350, "50 kg" → "50kg", only letters and digits: "cement 50kg"."""
    t = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"(\d),(?=\d{3})", r"\1", t)
    t = re.sub(rf"(\d)\s+({UNITS})\b", r"\1\2", t)
    return " ".join(re.findall(r"[a-z0-9]+", t))


@lru_cache(maxsize=4096)
def grams(value):
    out = set()
    for w in plain(value).split():
        w = f"  {w} "
        out |= {w[i:i + 3] for i in range(len(w) - 2)}
    return frozenset(out)


def similarity(a, b):
    """pg_trgm similarity(): shared pieces / all pieces, 0 to 1."""
    x, y = grams(a), grams(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def word_similarity(word, value):
    """pg_trgm word_similarity(): how well `word` matches its best part of `value` (a word or two), 0 to 1."""
    w = grams(word)
    if not w:
        return 0.0
    parts = plain(value).split()
    parts += [" ".join(parts[i:i + 2]) for i in range(len(parts) - 1)]
    return max((len(w & grams(p)) / len(w) for p in parts), default=0.0)


def looks_alike(a, b):
    """How much two product names look alike, 0 to 1 (1: the same once case, accents and spaces are ignored).
    "Cemnt 50kg" ~ "Cement 50kg" 0.64; "cement" ~ "Cement 50kg" 0.8 (all its words are in it); "Rice" ~ "Sugar" 0."""
    pa, pb = plain(a), plain(b)
    if not pa or not pb:
        return 0.0
    if pa == pb or sorted(pa.split()) == sorted(pb.split()):
        return 1.0
    score = similarity(pa, pb)
    short, long_ = sorted((pa.split(), pb.split()), key=len)
    if all(w in long_ for w in short) and any(len(w) >= 3 and not w.isdigit() for w in short):
        score = max(score, 0.8)
    return score


def alike(name, products, limit=5):
    """Products whose name looks like `name` (best first): [(score, product)]. Different numbers (sizes) must look
    much closer, so Cement 25kg is not taken for Cement 50kg."""
    digits = set(re.findall(r"\d+", plain(name)))
    found = []
    for p in products:
        score = looks_alike(name, p.name)
        theirs = set(re.findall(r"\d+", plain(p.name)))
        need = ALIKE_OTHER_SIZE if digits and theirs and digits != theirs else ALIKE
        if score >= need:
            found.append((score, p))
    found.sort(key=lambda x: (-x[0], x[1].name.lower()))
    return found[:limit]


# ---------------------------------------------------------------- the database side
@event.listens_for(Engine, "connect")
def _sqlite_trigrams(dbapi_connection, _record):
    """SQLite has no pg_trgm: give it the same word_similarity() and similarity()."""
    import sqlite3

    if isinstance(dbapi_connection, sqlite3.Connection):
        dbapi_connection.create_function("word_similarity", 2, lambda w, v: word_similarity(w or "", v or ""),
                                         deterministic=True)
        dbapi_connection.create_function("similarity", 2, lambda a, b: similarity(a or "", b or ""), deterministic=True)


_READY = {}


def trigrams_ready():
    """Can the database forgive typos: SQLite always (above); PostgreSQL once pg_trgm is on (indexes.sql)."""
    from app.extensions import db

    engine = db.engine
    if engine.url.get_backend_name() != "postgresql":
        return True
    if engine.url not in _READY:
        try:
            with engine.connect() as c:
                _READY[engine.url] = bool(c.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")).first())
        except Exception:  # noqa: BLE001 - no typo forgiving rather than a broken page
            _READY[engine.url] = False
    return _READY[engine.url]


# Columns searched in lists (the GIN trigram indexes keep "contains" searches fast however long the lists grow)
INDEXED = {
    "sales": ("customer_name", "notes", "txn_no", "deliver_to"),
    "sale_items": ("product_name",),
    "partners": ("name", "phone", "email", "address"),
    "transactions": ("description", "party", "category", "txn_no"),
    "products": ("name", "sku"),
    "stock_movements": ("note", "txn_no"),
    "users": ("full_name",),
}


def make_indexes(connection):
    """PostgreSQL: turn pg_trgm on and add the GIN trigram indexes (each once). Returns how many are there.
    A host that doesn't allow the extension: searching still works, only without typo forgiving."""
    if connection.engine.url.get_backend_name() != "postgresql":
        return 0
    connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    made = 0
    for table, columns in INDEXED.items():
        for col in columns:
            connection.execute(text(f"CREATE INDEX IF NOT EXISTS ix_trgm_{table}_{col} ON {table} "
                                    f"USING gin ({col} gin_trgm_ops)"))
            made += 1
    _READY.clear()
    return made
