import re

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.utils.blobstore import StoredFile
from app.models.mixins import TenantMixin, TimestampMixin, as_utc


class Role:
    VIEW_ONLY = "view_only"
    STAFF = "staff"
    MANAGER = "manager"
    ADMIN = "admin"
    # Only the audit jobs (Surveys → Audits): below every other role, so no other page lets them in
    AUDITOR = "auditor"

    LEVELS = {AUDITOR: -1, VIEW_ONLY: 0, STAFF: 1, MANAGER: 2, ADMIN: 3}
    LABELS = {
        VIEW_ONLY: "View only",
        STAFF: "Staff",
        MANAGER: "Manager",
        ADMIN: "Administrator",
        AUDITOR: "Auditor",
    }
    # No list comprehension here: inside a class body it can't see LABELS / STAFF (NameError).
    CHOICES = [
        (STAFF, LABELS[STAFF]),
        (MANAGER, LABELS[MANAGER]),
        (ADMIN, LABELS[ADMIN]),
        (VIEW_ONLY, LABELS[VIEW_ONLY]),
        (AUDITOR, LABELS[AUDITOR]),
    ]


USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,64}$")


class User(UserMixin, TenantMixin, TimestampMixin, db.Model):
    """A person who can sign in to one business. Usernames are unique per business, not globally."""

    __tablename__ = "users"
    __table_args__ = (db.UniqueConstraint("business_id", "username", name="uq_users_business_username"),)

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255))
    phone = db.Column(db.String(40))
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=Role.STAFF)

    must_change_password = db.Column(db.Boolean, nullable=False, default=True)
    is_active_account = db.Column(db.Boolean, nullable=False, default=True)
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime(timezone=True))
    last_login_at = db.Column(db.DateTime(timezone=True))
    last_seen_at = db.Column(db.DateTime(timezone=True))   # the last page or action (at most once a minute)
    # the last activity of the signed-in session (unix time): a later copy of a timed-out session is refused
    idle_out = db.Column(db.Float)
    # …and on what: "phone" (a phone or tablet browser), "computer" (a computer browser), "app" (the Windows app)
    last_device = db.Column(db.String(10))
    # Profile picture (JPEG, 256 × 256), deferred: loaded only when served
    photo = db.deferred(db.Column(StoredFile("photos", "image/jpeg")))      # in Vercel Blob (app/utils/blobstore.py)
    photo_version = db.Column(db.Integer)           # empty = no picture (initials are shown)
    timezone = db.Column(db.String(64))             # e.g. "Africa/Kigali"; empty = the business's (app/utils/timezones.py)
    # A manager the administrator lets work offline (Employees; administrators always may) — app/utils/offline_lock.py
    can_work_offline = db.Column(db.Boolean)

    # the same person in another branch: a row there pointing at their account row (sign-in, password, photo)
    person_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # One device at a time (app/utils/one_device.py): changes at each sign-in; other devices then sign out
    session_key = db.Column(db.String(32))

    business = db.relationship("Business", back_populates="users")

    # ---- creation -------------------------------------------------------
    @staticmethod
    def normalize_username(username):
        return (username or "").strip().lower()

    @classmethod
    def create(cls, business, username, full_name, password, role=Role.STAFF, email=None, must_change_password=True):
        username = cls.normalize_username(username)
        if not USERNAME_RE.match(username):
            raise ValueError("Username must be 3–64 characters: letters, numbers, dot, dash or underscore.")
        if role not in Role.LEVELS:
            raise ValueError(f"Unknown role '{role}'.")
        from app.utils.branch_access import family_ids          # one person, one username, in every branch
        if cls.query.filter(cls.business_id.in_(family_ids(business)), cls.username == username).first():
            raise ValueError(f"The username '{username}' is already taken in {business.name}.")
        user = cls(
            business_id=business.id,
            username=username,
            full_name=" ".join(full_name.split()),
            email=(email or None),
            role=role,
            must_change_password=must_change_password,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        return user

    # ---- passwords ------------------------------------------------------
    @property
    def account(self):
        """The row this person signs in with (themselves, unless this is their row in another branch)."""
        if self.person_id:
            found = db.session.get(User, self.person_id)
            if found is not None:
                return found
        return self

    def rows(self):
        """Every row of this person: their account and their rows in other branches."""
        account = self.account
        others = User.query.filter(User.person_id == account.id).all() if account.id else []
        return [account] + [u for u in others if u.id != account.id]

    def set_password(self, password):
        """The same password in every branch (each row keeps a copy, so any row can become the account)."""
        hashed = generate_password_hash(password)
        self.password_hash = hashed
        if self.id:
            for row in self.rows():
                row.password_hash = hashed

    def check_password(self, password):
        return check_password_hash(self.account.password_hash, password or "")

    def is_locked(self, now):
        locked = as_utc(self.locked_until)
        return locked is not None and locked > now

    kind = "business"   # CountWell Personal users have kind = "personal" (see app/models/personal.py)

    # ---- permissions ----------------------------------------------------
    def has_role(self, minimum):
        return Role.LEVELS.get(self.role, -9) >= Role.LEVELS[minimum]

    @property
    def is_auditor(self):
        """Sees only the audit jobs."""
        return self.role == Role.AUDITOR

    @property
    def is_active(self):  # used by Flask-Login
        if not (self.is_active_account and self.business):
            return False
        company = self.business.company
        if not (company and company.is_active and self.business.is_active):
            return False
        return self.account is self or bool(self.account.is_active_account)

    # ---- display helpers ------------------------------------------------
    @property
    def first_name(self):
        return self.full_name.split()[0] if self.full_name else self.username

    LIVE_MINUTES = 5            # active this recently = "Live" on the Employees page

    @property
    def seen(self):
        """("live" | "ago" | "never", hours): Employees → Last seen. Live = used the app in the last 5 minutes."""
        from datetime import datetime, timezone

        when = as_utc(self.last_seen_at) or as_utc(self.last_login_at)
        if when is None:
            return "never", None
        minutes = (datetime.now(timezone.utc) - when).total_seconds() / 60
        return ("live", 0) if minutes < self.LIVE_MINUTES else ("ago", int(minutes // 60))

    @property
    def seen_short(self):
        """The Last seen label, exact: "" (live: a green dot), 12min, 3h30min, 3h, 2d 5h, 2d."""
        from datetime import datetime, timezone

        how, _ = self.seen
        if how != "ago":
            return ""
        minutes = int((datetime.now(timezone.utc) - self.seen_at).total_seconds() // 60)
        if minutes < 60:
            return f"{max(minutes, 1)}min"
        hours, mins = divmod(minutes, 60)
        if hours < 24:
            return f"{hours}h{mins}min" if mins else f"{hours}h"
        days, hours = divmod(hours, 24)
        return f"{days}d {hours}h" if hours else f"{days}d"

    @property
    def seen_tone(self):
        """How the label is shown: "" up to 5 hours, "warn" up to 15 hours (amber), "bad" after (red)."""
        from datetime import datetime, timezone

        how, _ = self.seen
        if how != "ago":
            return ""
        hours = (datetime.now(timezone.utc) - self.seen_at).total_seconds() / 3600
        return "bad" if hours > 15 else "warn" if hours > 5 else ""

    @property
    def off_reason(self):
        """Why this person can't sign in (or was signed out), in words for them; None when they can."""
        if self.is_active:
            return None
        if not self.is_active_account or (self.account is not self and not self.account.is_active_account):
            return "Your account is switched off. Ask your administrator to turn it back on."
        return "Your business is switched off. Ask your administrator."

    @property
    def seen_at(self):
        return as_utc(self.last_seen_at) or as_utc(self.last_login_at)

    @property
    def role_label(self):
        return Role.LABELS.get(self.role, self.role)

    def __repr__(self):
        return f"<User {self.username}@{self.business_id}>"
