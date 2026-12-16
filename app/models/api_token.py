"""Desktop app sign-ins: the app sends "Authorization: Bearer cw1_…"; only the token's SHA-256 is stored. It ends
on sign-out, after IDLE_TIMEOUT unused, after EXPIRES_DAYS, on a password change, or when the account or business
is switched off."""
from app.extensions import db
from app.models.mixins import utcnow


class ApiToken(db.Model):
    __tablename__ = "api_tokens"

    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    device = db.Column(db.String(80), nullable=False, default="")      # "Windows desktop app", as the app says
    password_mark = db.Column(db.String(16), nullable=False)          # the password it was made with (changed: no more)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    last_used_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    revoked_at = db.Column(db.DateTime(timezone=True))

    user = db.relationship("User")
