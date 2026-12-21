"""Weekly reports (Reports → Weekly): every week ending Saturday, CountWellOne prepares one by itself (orders,
purchases, profit or loss, who did what, customers who owe), kept as it was that day. Administrators review it and
share it with people of the company, who see it when signed in (reports/weekly.py)."""
import json

from app.extensions import db
from app.models.mixins import TenantMixin, utcnow


class WeeklyReport(TenantMixin, db.Model):
    __tablename__ = "weekly_reports"
    __table_args__ = (db.UniqueConstraint("business_id", "week_end", name="uq_weekly_reports_business_week"),)

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(16), nullable=False, unique=True)      # in its address
    week_start = db.Column(db.Date, nullable=False)                    # a Sunday
    week_end = db.Column(db.Date, nullable=False, index=True)          # the Saturday
    data = db.Column(db.Text, nullable=False)                          # the numbers as prepared (JSON, smallest units)
    made_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    reviewed_at = db.Column(db.DateTime(timezone=True))
    reviewed_by_name = db.Column(db.String(160))
    shared_with = db.Column(db.Text)                                   # JSON list of user ids

    @property
    def numbers(self):
        return json.loads(self.data or "{}")

    @property
    def shared_ids(self):
        try:
            return [int(i) for i in json.loads(self.shared_with or "[]")]
        except (ValueError, TypeError):
            return []
