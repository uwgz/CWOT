"""The 6-digit sign-in codes sent by email: after the right password, every sign-in (business, personal,
platform) needs the code too. See app/utils/login_code.py."""
from app.extensions import db
from app.models.mixins import utcnow


class LoginCode(db.Model):
    __tablename__ = "login_codes"

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(64), nullable=False, unique=True, index=True)   # kept in the browser's session
    kind = db.Column(db.String(10), nullable=False)          # business | personal | platform
    account_id = db.Column(db.Integer, nullable=False)       # users.id, personal_users.id or platform_admins.id
    code_hash = db.Column(db.String(64), nullable=False)     # never the code itself
    next_url = db.Column(db.String(500))                     # where to go once signed in
    tries = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    sent_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    used_at = db.Column(db.DateTime(timezone=True))
