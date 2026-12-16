"""Working offline (app/utils/offline_lock.py): one person takes the business offline in the desktop app; while
active, everyone else only views records. It ends "synced" (sent through the website's rules) or "discarded" (an
administrator ended it; that computer then sends nothing)."""
from app.extensions import db
from app.models.mixins import utcnow

STATUSES = ("active", "synced", "discarded")


class OfflineSession(db.Model):
    __tablename__ = "business_offline_sessions"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(24), nullable=False, unique=True, index=True)     # the app's ticket; never the id
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    user_name = db.Column(db.String(120), nullable=False)       # kept as it was (shown to everyone else)
    status = db.Column(db.String(10), nullable=False, default="active", index=True)
    started_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = db.Column(db.DateTime(timezone=True))
    ended_by_name = db.Column(db.String(120))                   # the administrator who discarded it
    sent = db.Column(db.Integer)                                # records sent back when it was synced
