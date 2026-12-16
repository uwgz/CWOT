""""I am not a bot": drag three random shapes into their outlines. Ids are random and the answer is in a signed token
(once, 10 minutes, not before 1.5 seconds); shapes are drawn differently each time. Passing lasts 30 minutes. The
Contact form also has a hidden field and rate limits."""
import math
import random
import secrets
import time

from flask import current_app, session
from itsdangerous import BadSignature, URLSafeTimedSerializer

SHAPES = ("circle", "square", "triangle", "star", "hexagon", "diamond")
COLORS = ("#0f766e", "#f5b229", "#e5484d", "#3b82f6", "#8b5cf6", "#10b981")
HOW_MANY = 3
GOOD_FOR_SECONDS = 600          # a check must be answered within 10 minutes
NOT_BEFORE_SECONDS = 1.5        # … and not sooner than this
HUMAN_FOR_SECONDS = 1800        # passing counts for 30 minutes
SESSION_KEY = "human_until"


def _corners(shape, rng):
    """The outline of a shape as points on a 100 × 100 square."""
    def ring(count, radius, turn=-90.0):
        return [(50 + radius * math.cos(math.radians(turn + i * 360 / count)),
                 50 + radius * math.sin(math.radians(turn + i * 360 / count))) for i in range(count)]
    if shape == "circle":
        return ring(rng.randint(28, 40), 38, rng.uniform(0, 360))
    if shape == "square":
        return [(14, 14), (86, 14), (86, 86), (14, 86)]
    if shape == "triangle":
        return [(50, 10), (90, 84), (10, 84)]
    if shape == "hexagon":
        return ring(6, 40, 0)
    if shape == "diamond":
        return [(50, 8), (90, 50), (50, 92), (10, 50)]
    star = []                                               # five points, every other one pulled in
    for i, (x, y) in enumerate(ring(10, 42)):
        if i % 2:
            x, y = 50 + (x - 50) * 0.45, 50 + (y - 50) * 0.45
        star.append((x, y))
    return star


def _drawing(shape, rng):
    """SVG path data for a shape: another starting corner and a hair's difference in each corner, every time."""
    points = _corners(shape, rng)
    start = rng.randrange(len(points))
    points = points[start:] + points[:start]
    jitter = [(x + rng.uniform(-0.6, 0.6), y + rng.uniform(-0.6, 0.6)) for x, y in points]
    return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in jitter) + " Z"


def _signer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="human-check")


def new_check(rng=None):
    """{"token", "shapes": [{"id", "path", "color"}], "outlines": [{"id", "path"}]} in different orders."""
    rng = rng or random.SystemRandom()
    chosen = rng.sample(SHAPES, HOW_MANY)
    colors = rng.sample(COLORS, HOW_MANY)
    shapes, outlines, answer = [], [], {}
    for shape, color in zip(chosen, colors):
        shape_id, outline_id = secrets.token_hex(4), secrets.token_hex(4)
        answer[shape_id] = outline_id
        shapes.append({"id": shape_id, "path": _drawing(shape, rng), "color": color})
        outlines.append({"id": outline_id, "path": _drawing(shape, rng)})
    rng.shuffle(shapes)
    rng.shuffle(outlines)
    token = _signer().dumps({"answer": answer, "once": secrets.token_hex(8), "at": time.time()})
    return {"token": token, "shapes": shapes, "outlines": outlines}


def passes(token, placed, now=None):
    """(True, None) when every shape was put in its own outline, in time, with a token not used before; else
    (False, why)."""
    from app.utils import ratelimit

    try:
        data = _signer().loads(token or "", max_age=GOOD_FOR_SECONDS)
    except BadSignature:                          # (an expired token is a BadSignature too)
        return False, "expired"
    now = now if now is not None else time.time()
    if now - float(data.get("at", 0)) < NOT_BEFORE_SECONDS:
        return False, "too fast"
    if ratelimit.hit("human_once", who=ratelimit.hashed("human-check", data.get("once"))) > 1:
        return False, "used"
    if not isinstance(placed, dict) or placed != data.get("answer"):
        return False, "wrong"
    return True, None


def mark_human():
    session[SESSION_KEY] = time.time() + HUMAN_FOR_SECONDS


def is_human():
    return float(session.get(SESSION_KEY) or 0) > time.time()
