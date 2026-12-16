"""Page timing: a Server-Timing header ("db": time and queries, "app": the page). Pages slower than PERF_SLOW_MS are
logged with their repeated queries grouped (N+1 stands out); PERF_LOG=all logs every page."""
import logging
import re
import time
from collections import Counter

from flask import current_app, g, has_request_context, request
from sqlalchemy import event

log = logging.getLogger("countwell.perf")
_SPACES = re.compile(r"\s+")
_NUMBERS = re.compile(r"\b\d+\b")


def _shape(statement):
    """The question without its values, so the same question for different rows counts as one shape."""
    return _NUMBERS.sub("?", _SPACES.sub(" ", statement))[:140]


def init_app(app, db):
    with app.app_context():
        engine = db.engine

    @event.listens_for(engine, "before_cursor_execute")
    def _start(conn, cursor, statement, parameters, context, executemany):
        if has_request_context():
            conn.info.setdefault("cw_t0", []).append(time.perf_counter())

    @event.listens_for(engine, "after_cursor_execute")
    def _end(conn, cursor, statement, parameters, context, executemany):
        if not has_request_context():
            return
        starts = conn.info.get("cw_t0")
        if not starts:
            return
        spent = time.perf_counter() - starts.pop()
        stats = g.setdefault("cw_db", {"n": 0, "t": 0.0, "shapes": Counter()})
        stats["n"] += 1
        stats["t"] += spent
        stats["shapes"][_shape(statement)] += 1

    @app.before_request
    def _clock_start():
        g.cw_t0 = time.perf_counter()

    @app.after_request
    def _clock_stop(response):
        t0 = g.get("cw_t0")
        if t0 is None:
            return response
        total = (time.perf_counter() - t0) * 1000
        stats = g.get("cw_db") or {"n": 0, "t": 0.0, "shapes": Counter()}
        db_ms = stats["t"] * 1000
        response.headers["Server-Timing"] = (f'db;dur={db_ms:.0f};desc="{stats["n"]} queries", '
                                             f'app;dur={total:.0f}')
        slow = current_app.config.get("PERF_SLOW_MS", 1000)
        if current_app.config.get("PERF_LOG") == "all" or total >= slow:
            top = stats["shapes"].most_common(3)
            repeated = " | ".join(f"{n}× {shape}" for shape, n in top if n > 1)
            log.warning("%s %.0f ms %s %s · db %.0f ms in %d queries%s",
                        "SLOW" if total >= slow else "PAGE", total, request.method, request.endpoint or request.path,
                        db_ms, stats["n"], f" · most repeated: {repeated}" if repeated else "")
        return response
