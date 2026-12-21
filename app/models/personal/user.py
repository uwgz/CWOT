"""CountWell Personal people, settings and profile photo (tables personal_…, classes Personal…)."""
from flask_login import UserMixin
from sqlalchemy import event, select
from sqlalchemy.orm import deferred
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.utils.blobstore import StoredFile
from app.models.mixins import utc_naive
from app.models.personal import username as usernames

# Defaults for how sensitive the red / blue transaction flags are (each person can change them in Settings)
FLAG_DEFAULTS = dict(mean_factor=3.0, month_share=0.5, pace_share=0.5, gap_share=0.02)

# Countries offered for the heir's phone number: (code, name, dial code)
COUNTRIES = [
    ("RW", "Rwanda", "+250"), ("BI", "Burundi", "+257"), ("CD", "DR Congo", "+243"),
    ("KE", "Kenya", "+254"), ("UG", "Uganda", "+256"), ("TZ", "Tanzania", "+255"),
    ("ET", "Ethiopia", "+251"), ("ZA", "South Africa", "+27"), ("NG", "Nigeria", "+234"),
    ("GH", "Ghana", "+233"), ("EG", "Egypt", "+20"), ("CA", "Canada", "+1"),
    ("US", "United States", "+1"), ("GB", "United Kingdom", "+44"), ("FR", "France", "+33"),
    ("DE", "Germany", "+49"), ("BE", "Belgium", "+32"), ("AE", "UAE", "+971"),
    ("IN", "India", "+91"), ("CN", "China", "+86"),
]


class PersonalUser(UserMixin, db.Model):
    __tablename__ = "personal_users"

    id = db.Column(db.Integer, primary_key=True)
    # the last activity of the signed-in session (unix time): a later copy of a timed-out session is refused
    idle_out = db.Column(db.Float)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password = db.Column(db.String(255), nullable=False)  # a hash, never the password
    # in every signed-in page's address (/jean.habimana/dashboard), made at sign-up; people sign in with their email
    username = db.Column(db.String(40), unique=True, nullable=False, index=True)

    # ---- heir (contacted if the account stays unopened) ----
    timezone = db.Column(db.String(64))         # the browser's, kept up to date, e.g. "America/Edmonton"
    timezone_chosen = db.Column(db.String(64))  # one the person chose in Settings (empty = follow the browser)
    heir_email = db.Column(db.String(255))
    heir_dial  = db.Column(db.String(6))    # "+250"
    heir_phone = db.Column(db.String(15))   # national digits only, "788123456"

    # ---- activity ----
    last_active = db.Column(db.DateTime, nullable=False, default=utc_naive, server_default=db.func.now())
    inactivity_warned_at = db.Column(db.DateTime)   # you were warned
    heir_notified_at = db.Column(db.DateTime)       # heir was emailed
    created_at = db.Column(db.DateTime, nullable=False, default=utc_naive)   # the first month is free
    subscription_off = db.Column(db.Boolean)        # True: switched off (can't sign in); empty/False: on
    off_reason = db.Column(db.String(20))           # 'unpaid' (switched off automatically) | 'manual'
    monthly_fee = db.Column(db.BigInteger)             # what this person pays a month (empty = the default in config)
    # AI suggests (app/insights): when they agreed to its terms (/ai-terms); empty: not yet, so nothing is worked out
    ai_terms_at = db.Column(db.DateTime)

    # ---- everything that belongs to the user ----
    accounts = db.relationship("PersonalAccount", back_populates="user", cascade="all, delete-orphan")
    transactions = db.relationship("PersonalTransaction", back_populates="user", cascade="all, delete-orphan")
    properties = db.relationship("PersonalProperty", back_populates="user", cascade="all, delete-orphan")
    loans = db.relationship("PersonalLoan", back_populates="user", cascade="all, delete-orphan")
    goals = db.relationship("PersonalGoal", back_populates="user", cascade="all, delete-orphan")
    journal_entries = db.relationship("PersonalJournalEntry", back_populates="user", cascade="all, delete-orphan")
    setting = db.relationship("PersonalSetting", back_populates="user", uselist=False, cascade="all, delete-orphan")
    photo = db.relationship("PersonalProfilePhoto", back_populates="user", uselist=False, cascade="all, delete-orphan")
    notifications = db.relationship("PersonalNotification", back_populates="user", cascade="all, delete-orphan")
    trackers = db.relationship("PersonalTracker", back_populates="user", cascade="all, delete-orphan")
    quotes = db.relationship("Quote", cascade="all, delete-orphan", order_by="Quote.id")      # their favourite quotes

    # ---- one sign-in for all of CountWellOne: business users and personal users share Flask-Login ----
    kind = "personal"              # business users have kind = "business"

    @property
    def zone(self):
        """The time zone their day is counted in: the one they chose, else their browser's."""
        return self.timezone_chosen or self.timezone
    must_change_password = False   # business-only idea; here so shared code can ask any user
    business = None

    def get_id(self):
        """'p:12' — so the shared sign-in knows this is a personal user, not business user 12."""
        return f"p:{self.id}"

    def has_role(self, minimum):
        return False               # personal users have no role in any business

    @property
    def switched_off(self):
        """Switched off by the platform (subscription not paid, or by hand): can't sign in, data kept."""
        return bool(self.subscription_off)

    def set_password(self, raw):
        self.password = generate_password_hash(raw)

    def check_password(self, raw):
        return check_password_hash(self.password, raw)

    @property
    def password_hash(self):
        """Same name as on business users, so app/utils/tokens.py makes reset links for both."""
        return self.password


def free_username(name, email, connection=None):
    """The first free username for this name and email (no numbers: jean.habimana, habimana.jean, jn.habimana …)."""
    def taken(names):
        query = select(PersonalUser.username).where(PersonalUser.username.in_(names))
        rows = connection.execute(query) if connection is not None else db.session.execute(query)
        return {row[0] for row in rows}
    return usernames.pick(name, email, taken)


@event.listens_for(PersonalUser, "before_insert")
def _give_username(mapper, connection, user):
    """Every new account gets a username, however it is created (platform, tests, commands)."""
    user.username = (user.username or "").strip().lower() or free_username(user.name, user.email, connection)


class PersonalPasswordReset(db.Model):
    __tablename__ = "personal_password_resets"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id", ondelete="CASCADE"), nullable=True)  # empty when no account
    created_at = db.Column(db.DateTime, nullable=False, default=utc_naive, index=True)
    pw_tail = db.Column(db.String(12), nullable=False, default="")


class PersonalSetting(db.Model):
    """One row per user: their preferences (for now just the base currency shown across the app)."""
    __tablename__ = "personal_settings"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, unique=True, index=True)
    base_currency = db.Column(db.String(3), nullable=False)
    flag_mean_factor = db.Column(db.Float, nullable=False, default=FLAG_DEFAULTS["mean_factor"],
                                 server_default=str(FLAG_DEFAULTS["mean_factor"]))
    flag_month_share = db.Column(db.Float, nullable=False, default=FLAG_DEFAULTS["month_share"],
                                 server_default=str(FLAG_DEFAULTS["month_share"]))
    flag_pace_share = db.Column(db.Float, nullable=False, default=FLAG_DEFAULTS["pace_share"],
                                server_default=str(FLAG_DEFAULTS["pace_share"]))
    flag_gap_share = db.Column(db.Float, nullable=False, default=FLAG_DEFAULTS["gap_share"],
                               server_default=str(FLAG_DEFAULTS["gap_share"]))

    user = db.relationship("PersonalUser", back_populates="setting")


class PersonalProfilePhoto(db.Model):
    """One row per user: the profile picture. The image bytes are deferred, so loading a user's photo row
    (for the avatar on every page) does not drag the image along; only the /settings/photo route reads them."""
    __tablename__ = "personal_profile_photos"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, unique=True, index=True)
    mime = db.Column(db.String(20), nullable=False)  # image/jpeg, image/png or image/webp
    data = deferred(db.Column(StoredFile("personal/photos"), nullable=False))   # in Vercel Blob
    updated_at = db.Column(db.DateTime, default=utc_naive, onupdate=utc_naive, nullable=False)

    user = db.relationship("PersonalUser", back_populates="photo")
