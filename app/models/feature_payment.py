"""Paid features (app/utils/features.py): the Desktop app, Offline work. Each runs from the day it is bought to
ends_on (the first day it stops); not renewed, it switches off — nothing is owed. The first month is free."""
from app.extensions import db
from app.models.mixins import TimestampMixin
from app.models.subscription import PaidIn


class FeaturePayment(PaidIn, TimestampMixin, db.Model):
    __tablename__ = "business_feature_payments"

    id = db.Column(db.Integer, primary_key=True)
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    feature = db.Column(db.String(20), nullable=False)            # "desktop" | "offline"
    starts_on = db.Column(db.Date, nullable=False)
    ends_on = db.Column(db.Date, nullable=False)                 # the day it switches off (not included)
    months = db.Column(db.Integer, nullable=False)
    renew_day = db.Column(db.Integer, nullable=False)            # its renewal day of the month (6 → the 6th)
    amount = db.Column(db.BigInteger, nullable=False, default=0)  # smallest unit of `currency`; 0 when free
    free = db.Column(db.Boolean, nullable=False, default=False)
    paid_on = db.Column(db.Date)
    method = db.Column(db.String(40))
    note = db.Column(db.String(255))
    recorded_by_name = db.Column(db.String(255))

    business = db.relationship("Business")

    @property
    def payer_name(self):
        return self.business.name if self.business else "—"


class PersonalFeaturePayment(PaidIn, TimestampMixin, db.Model):
    """The same, for a CountWell Personal account (app/utils/features.py, personal_…): AI suggests."""
    __tablename__ = "personal_feature_payments"

    id = db.Column(db.Integer, primary_key=True)
    personal_user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id", ondelete="CASCADE"), nullable=False,
                                 index=True)
    feature = db.Column(db.String(20), nullable=False)            # "ai"
    starts_on = db.Column(db.Date, nullable=False)
    ends_on = db.Column(db.Date, nullable=False)                 # the day it switches off (not included)
    months = db.Column(db.Integer, nullable=False)
    renew_day = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.BigInteger, nullable=False, default=0)  # smallest unit of `currency`; 0 when free
    free = db.Column(db.Boolean, nullable=False, default=False)
    paid_on = db.Column(db.Date)
    method = db.Column(db.String(40))
    note = db.Column(db.String(255))
    recorded_by_name = db.Column(db.String(255))

    person = db.relationship("PersonalUser")

    @property
    def payer_name(self):
        return self.person.name if self.person else "—"
