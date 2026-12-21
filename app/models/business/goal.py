from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin
from app.utils.timezones import business_today


class BusinessGoal(TenantMixin, TimestampMixin, db.Model):
    """A profit goal (Dashboard, administrators): make `amount` of net profit, counted from `started_on`, by
    `target_date`. One active at a time; reached ones keep their completed_on."""

    __tablename__ = "business_goals"

    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.BigInteger, nullable=False)              # smallest unit
    target_date = db.Column(db.Date, nullable=False)
    started_on = db.Column(db.Date, nullable=False, default=lambda: business_today())
    completed_on = db.Column(db.Date)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
