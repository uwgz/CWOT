"""Files (logos, photos, documents, signatures …) live only in Vercel Blob. File columns use `StoredFile`: writing
uploads the bytes and keeps b"cwblob:" + the address; reading downloads them. A save fails clearly if Blob can't
be reached.

    BLOB_READ_WRITE_TOKEN, BLOB_STORE_ID, BLOB_ACCESS ("public" | "private")    environment variables
    FILE_STORE = "memory"                                                     for the tests

Addresses are random. Public logos are served straight from Blob; other files go through the app, which checks who
asks. `flask blob-cleanup` (daily) removes files nothing points to."""
import logging
import secrets
import threading
from collections import OrderedDict

from flask import current_app, has_app_context
from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator

log = logging.getLogger(__name__)
MARKER = b"cwblob:"
_memory = {}                                   # FILE_STORE = "memory" (tests): url → bytes
_cache = OrderedDict()                         # the last files read in this process (a warm function reads them once)
_cache_lock = threading.Lock()
CACHE_FILES, CACHE_BYTES = 64, 16 * 1024 * 1024


class BlobError(RuntimeError):
    """Files can't be saved or read (Blob isn't set up, or can't be reached). Shown as a 503 page."""


def mode():
    """'blob' (Vercel Blob), 'memory' (the tests) or 'off' (Blob isn't set up: files can't be saved)."""
    if not has_app_context():
        return "off"
    cfg = current_app.config
    if (cfg.get("FILE_STORE") or "").strip().lower() == "memory":
        return "memory"
    return "blob" if (cfg.get("BLOB_READ_WRITE_TOKEN") or cfg.get("BLOB_STORE_ID")) else "off"


def access():
    return "private" if (current_app.config.get("BLOB_ACCESS") or "public").strip().lower() == "private" else "public"


def _sdk():
    try:
        from vercel.blob import sync as blob            # pip: vercel-blob (>= 0.5)
    except ImportError as e:                           # pragma: no cover - only without the package
        raise BlobError("The vercel-blob package is missing (pip install -r requirements.txt).") from e
    return blob


def is_ref(value):
    return isinstance(value, (bytes, bytearray, memoryview)) and bytes(value[:len(MARKER)]) == MARKER


def url_of(value):
    """The Blob address kept in a column's raw value, or None."""
    return bytes(value[len(MARKER):]).decode() if is_ref(value) else None


def put(folder, data, content_type="application/octet-stream"):
    """Upload bytes; returns their address."""
    name = f"{folder}/{secrets.token_hex(8)}"
    if mode() == "off":
        raise BlobError("Vercel Blob isn't set up: set BLOB_READ_WRITE_TOKEN, BLOB_STORE_ID and BLOB_ACCESS.")
    if mode() == "memory":
        url = f"https://memory.blob.local/{name}"
        _memory[url] = bytes(data)
        return url
    blob = _sdk()
    try:
        res = blob.put_blob(name, bytes(data), access=access(), content_type=content_type, add_random_suffix=True,
                            cache_control_max_age=31536000)          # never changes: a new file gets a new address
    except Exception as e:  # noqa: BLE001
        raise BlobError(f"Upload to Vercel Blob failed: {e}") from e
    return res.url


def get(url):
    with _cache_lock:
        if url in _cache:
            _cache.move_to_end(url)
            return _cache[url]
    if url.startswith("https://memory.blob.local/"):
        if url not in _memory:
            raise BlobError("File not found in the memory store.")
        data = _memory[url]
    else:
        try:
            data = _sdk().get_blob(url, access=access()).body
        except Exception as e:  # noqa: BLE001
            raise BlobError(f"Reading from Vercel Blob failed: {e}") from e
    if len(data) <= CACHE_BYTES // 4:
        with _cache_lock:
            _cache[url] = data
            while len(_cache) > CACHE_FILES or sum(map(len, _cache.values())) > CACHE_BYTES:
                _cache.popitem(last=False)
    return data


def delete(urls):
    urls = [u for u in urls if u]
    if not urls:
        return
    with _cache_lock:
        for u in urls:
            _cache.pop(u, None)
    memory = [u for u in urls if u.startswith("https://memory.blob.local/")]
    for u in memory:
        _memory.pop(u, None)
    rest = [u for u in urls if u not in memory]
    blob = _sdk() if rest else None
    for i in range(0, len(rest), 1000):
        blob.delete_blob(rest[i:i + 1000])


def listing():
    """(url, uploaded_at) of every file in the store."""
    if mode() == "memory":
        from datetime import datetime, timezone
        return [(u, datetime(2000, 1, 1, tzinfo=timezone.utc)) for u in _memory]
    return [(b.url, b.uploaded_at) for b in _sdk().query_blobs()]


class StoredFile(TypeDecorator):
    """A file column: plain bytes for the app, a Blob reference in the database (see the top of this file)."""

    impl = LargeBinary
    cache_ok = True

    def __init__(self, folder, content_type="application/octet-stream", *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.folder, self.content_type = folder, content_type

    def process_bind_param(self, value, dialect):
        if value is None or is_ref(value):
            return value
        if not len(value):
            return None
        return MARKER + put(self.folder, value, self.content_type).encode()     # BlobError if it can't be saved

    def process_result_value(self, value, dialect):
        if value is None or not is_ref(value):
            return None                                   # only files in Blob exist for the app
        return get(url_of(value))


def raw(column_attr):
    """A column as stored (the reference, not the file), for queries: db.session.query(raw(Business.logo))."""
    from sqlalchemy import type_coerce

    return type_coerce(column_attr, LargeBinary)


def file_columns():
    """Every (model, column name) holding a file."""
    from app.models import (BlogPost, Business, BusinessAudit, BusinessAuditPhoto, BusinessDocument, ProductPhoto, Proof,
                            TaskDone, User, WorkReportFile)
    from app.models.personal.property import PersonalPropertyDocument
    from app.models.personal.user import PersonalProfilePhoto

    return [(Business, "logo"), (User, "photo"), (BusinessDocument, "data"), (WorkReportFile, "data"),
            (BusinessAudit, "signature"), (BusinessAuditPhoto, "data"), (PersonalPropertyDocument, "data"),
            (PersonalProfilePhoto, "data"), (ProductPhoto, "data"), (Business, "chat_photo"), (BlogPost, "cover"),
            (Proof, "data"), (TaskDone, "photo")]


def referenced():
    """The Blob addresses the database points to now."""
    from app.extensions import db

    found = set()
    for model, name in file_columns():
        col = getattr(model, name)
        for (value,) in db.session.query(raw(col)).filter(col.isnot(None)):
            u = url_of(value)
            if u:
                found.add(u)
    return found


def cleanup(min_age_hours=24):
    """Remove files no row points to any more (deleted or replaced), once they are a day old. Returns how many."""
    from datetime import datetime, timedelta, timezone

    if mode() == "off":
        return 0
    keep = referenced()
    limit = datetime.now(timezone.utc) - timedelta(hours=min_age_hours)
    gone = [u for u, at in listing() if u not in keep and (at is None or at.astimezone(timezone.utc) < limit)]
    delete(gone)
    return len(gone)
