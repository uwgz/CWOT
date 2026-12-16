"""Subscriptions of businesses and CountWell Personal accounts, recorded by the platform administrator. Fees are
in the prices' currency; each payment keeps its own (PaidIn). A month can be used when it is the first month or
inside a payment; otherwise the account is switched off, and a payment covering it switches it back on."""
from datetime import date

from app.extensions import db
from app.models.mixins import TimestampMixin

METHODS = ["Cash", "Mobile money", "Bank transfer", "Other"]


def month_key(d):
    return f"{d.year:04d}-{d.month:02d}"


def add_months(key, n):
    year, month = (int(x) for x in key.split("-"))
    i = year * 12 + month - 1 + n
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def month_label(key, short=False):
    year, month = (int(x) for x in key.split("-"))
    return date(year, month, 1).strftime("%b %Y" if short else "%B %Y")


class PaidIn:
    """The currency a payment was received in: its amount is in that currency's smallest unit (empty: free)."""

    currency = db.Column(db.String(3))

    @property
    def cur(self):
        return self.currency


class PaymentPeriod(PaidIn):
    """What every subscription payment knows about the months it covers."""

    @property
    def recorded_by_label(self):
        return self.recorded_by_name or "Platform administrator"

    @property
    def end_month(self):
        return add_months(self.start_month, self.months - 1)

    @property
    def month_keys(self):
        return [add_months(self.start_month, i) for i in range(self.months)]

    @property
    def period_label(self):
        if self.months == 1:
            return month_label(self.start_month)
        return f"{month_label(self.start_month, True)} – {month_label(self.end_month, True)}"

    @property
    def plan(self):
        return "Yearly" if self.months == 12 else ("Monthly" if self.months == 1 else f"{self.months} months")


class SubscriptionPayment(PaymentPeriod, TimestampMixin, db.Model):
    """A business paid for one or more months."""

    __tablename__ = "subscription_payments"

    id = db.Column(db.Integer, primary_key=True)
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    start_month = db.Column(db.String(7), nullable=False, index=True)   # '2026-12'
    months = db.Column(db.Integer, nullable=False, default=1)           # 1 = monthly, 12 = yearly
    amount = db.Column(db.BigInteger, nullable=False)                   # smallest unit of `currency` (12.50 USD = 1250)
    paid_on = db.Column(db.Date, nullable=False, default=date.today)
    method = db.Column(db.String(30), nullable=False, default="Cash")
    note = db.Column(db.String(200))
    recorded_by_id = db.Column(db.Integer, db.ForeignKey("platform_admins.id", ondelete="SET NULL"))
    recorded_by_name = db.Column(db.String(255))     # who entered it, kept even if that administrator is removed

    business = db.relationship("Business")
    recorded_by = db.relationship("PlatformAdmin")

    kind = "business"

    @property
    def payer_name(self):
        return self.business.name

    @property
    def payer_ref(self):
        return self.business.username


class PersonalSubscriptionPayment(PaymentPeriod, TimestampMixin, db.Model):
    """A CountWell Personal account holder paid for one or more months (same rules as a business)."""

    __tablename__ = "personal_subscription_payments"

    id = db.Column(db.Integer, primary_key=True)
    # empty once the account is deleted: person_name / person_email say who it was
    personal_user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id", ondelete="SET NULL"), index=True)
    person_name = db.Column(db.String(120))
    person_email = db.Column(db.String(255))
    start_month = db.Column(db.String(7), nullable=False, index=True)
    months = db.Column(db.Integer, nullable=False, default=1)
    amount = db.Column(db.BigInteger, nullable=False)                   # cents of the subscription currency (12.50 USD = 1250)
    paid_on = db.Column(db.Date, nullable=False, default=date.today)
    method = db.Column(db.String(30), nullable=False, default="Cash")
    note = db.Column(db.String(200))
    recorded_by_id = db.Column(db.Integer, db.ForeignKey("platform_admins.id", ondelete="SET NULL"))
    recorded_by_name = db.Column(db.String(255))

    person = db.relationship("PersonalUser")
    recorded_by = db.relationship("PlatformAdmin")

    kind = "personal"

    @property
    def deleted(self):
        """The account was deleted; the payment was kept."""
        return self.personal_user_id is None

    @property
    def payer_name(self):
        return self.person.name if self.person is not None else (self.person_name or "Deleted account")

    @property
    def payer_ref(self):
        return f"p{self.personal_user_id}" if self.personal_user_id else None


class PlatformNotification(TimestampMixin, db.Model):
    """Alerts for the platform administrator(s): subscriptions due, businesses switched off …"""

    __tablename__ = "platform_notifications"

    KINDS = {
        "due": ("clock", "#f59e0b"),
        "off": ("warn", "#ef4444"),
        "paid": ("cash", "#10b981"),
        "business": ("building", "#3b82f6"),
        "info": ("bell", "#64748b"),
    }

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, default="info")
    key = db.Column(db.String(80), nullable=False, unique=True)   # the same alert is never raised twice
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.String(400))
    link = db.Column(db.String(200))
    read_at = db.Column(db.DateTime(timezone=True))
    deleted_at = db.Column(db.DateTime(timezone=True))

    @property
    def icon(self):
        return self.KINDS.get(self.kind, self.KINDS["info"])[0]

    @property
    def color(self):
        return self.KINDS.get(self.kind, self.KINDS["info"])[1]
