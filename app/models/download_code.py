"""Desktop app codes, one per computer the business may use (app/utils/desktop_seats.py). Only the last 4
characters are ever shown. An administrator gives each to one person for good; that person may then download and
sign in to the app."""
from app.extensions import db
from app.models.mixins import utcnow


class DownloadCode(db.Model):
    __tablename__ = "download_codes"

    id = db.Column(db.Integer, primary_key=True)
    code_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)   # sha256 of the 16 characters
    last4 = db.Column(db.String(4), nullable=False)
    label = db.Column(db.String(120), nullable=False)          # who it is for, e.g. "One Transport LTD"
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="SET NULL"), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)   # who has it
    shared_at = db.Column(db.DateTime(timezone=True))
    shared_by = db.Column(db.String(120))
    max_uses = db.Column(db.Integer)                            # empty = no limit
    uses = db.Column(db.Integer, nullable=False, default=0)    # times the code opened the downloads
    expires_at = db.Column(db.DateTime(timezone=True))
    revoked_at = db.Column(db.DateTime(timezone=True))
    last_used_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    created_by = db.Column(db.String(120))

    business = db.relationship("Business", lazy="joined")
    user = db.relationship("User")
