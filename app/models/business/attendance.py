"""Clock in / clock out. One row = one stretch of work; a row left open from an earlier day stays open ("No
clock-out" in Reports → Attendance) and clocking in starts a new one."""
from app.extensions import db
from app.models.mixins import TenantMixin, as_utc, utcnow


class Attendance(TenantMixin, db.Model):
    __tablename__ = "attendance"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    user_name = db.Column(db.String(120), nullable=False)       # kept even if the account is removed
    day = db.Column(db.Date, nullable=False, index=True)          # the day it started, in the person's time zone
    clock_in = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    clock_out = db.Column(db.DateTime(timezone=True))
    clock_out_by = db.Column(db.String(120))                      # an administrator set it (a forgotten clock-out)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User")

    @property
    def is_open(self):
        return self.clock_out is None

    def seconds(self, now=None):
        """How long this stretch lasted (up to now while still open)."""
        end = as_utc(self.clock_out) or now
        if end is None:
            return 0
        return max(0, int((end - as_utc(self.clock_in)).total_seconds()))
