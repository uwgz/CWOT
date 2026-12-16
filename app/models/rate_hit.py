"""How many times one visitor (a hashed IP address, never the address itself) has tried something lately.
See app/utils/ratelimit.py."""
from app.extensions import db


class RateHit(db.Model):
    __tablename__ = "rate_hits"

    key = db.Column(db.String(80), primary_key=True)        # "signin:3f9a…" — the kind of try and the hashed address
    slot = db.Column(db.Integer, primary_key=True)           # which stretch of time (seconds since 1970 // its length)
    count = db.Column(db.Integer, nullable=False, default=0)
