"""Platform administrator: runs CountWell One (/altar/login), creates and switches off businesses; never sees their
sales, stock or money."""
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models.mixins import TimestampMixin, as_utc
from app.utils.blobstore import StoredFile


class PlatformAdmin(TimestampMixin, db.Model):
    __tablename__ = "platform_admins"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    full_name = db.Column(db.String(120), nullable=False, default="Platform administrator")
    password_hash = db.Column(db.String(255), nullable=False)
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime(timezone=True))
    # the last activity of the signed-in session (unix time): a later copy of a timed-out session is refused
    idle_out = db.Column(db.Float)
    last_login_at = db.Column(db.DateTime(timezone=True))
    # Profile picture (JPEG, 256 × 256, in Vercel Blob), deferred: loaded only when served; empty = initials
    photo = db.deferred(db.Column(StoredFile("photos", "image/jpeg")))
    photo_version = db.Column(db.Integer)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password or "")

    def is_locked(self, now):
        locked = as_utc(self.locked_until)
        return locked is not None and locked > now

    @classmethod
    def ensure(cls, email, password, full_name=None):
        """Create the platform administrator if there isn't one with this email yet (password is never overwritten)."""
        email = (email or "").strip().lower()
        if not email or not password:
            return None
        admin = cls.query.filter_by(email=email).first()
        if admin is None:
            admin = cls(email=email, full_name=full_name or "Platform administrator")
            admin.set_password(password)
            db.session.add(admin)
            db.session.flush()
        return admin
