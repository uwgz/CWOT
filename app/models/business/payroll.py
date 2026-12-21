
from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin
from app.utils.timezones import business_today

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def period_key(d):
    """date(2026, 11, 5) -> '2026-11'"""
    return f"{d.year:04d}-{d.month:02d}"


def period_label(key):
    """'2026-11' -> 'November 2026'"""
    try:
        year, month = key.split("-")
        return f"{MONTHS[int(month) - 1]} {int(year)}"
    except (ValueError, IndexError, AttributeError):
        return key or ""


def shift_period(key, months):
    year, month = (int(x) for x in key.split("-"))
    index = year * 12 + (month - 1) + months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


class SalaryPayment(TenantMixin, TimestampMixin, db.Model):
    """One salary payment to one employee for one month. The money side is a Transaction (kind='salary')."""

    __tablename__ = "salary_payments"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="SET NULL"), index=True)
    employee_name = db.Column(db.String(120), nullable=False)  # kept even if the employee is removed
    period = db.Column(db.String(7), nullable=False, index=True)  # '2026-11'
    basic = db.Column(db.BigInteger, nullable=False, default=0)
    bonus = db.Column(db.BigInteger, nullable=False, default=0)
    net = db.Column(db.BigInteger, nullable=False)  # basic + bonus
    paid_on = db.Column(db.Date, nullable=False, default=lambda: business_today())
    txn_no = db.Column(db.String(12), index=True)   # transaction number, e.g. SRL-04, same as its Finance entry (app/utils/txno.py)
    transaction_id = db.Column(db.Integer, db.ForeignKey("transactions.id", ondelete="SET NULL"))
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))

    employee = db.relationship("Employee")
    transaction = db.relationship("Transaction")

    @property
    def period_label(self):
        return period_label(self.period)
