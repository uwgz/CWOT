"""A business's trackers (Reports → Trackers): items × periods with amounts and column totals
(app/utils/tracker_table.py), in whole cents, addressed by a code."""
from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin
from app.utils.tracker_table import column_total


class BusinessTracker(TenantMixin, TimestampMixin, db.Model):
    __tablename__ = "trackers"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(12), nullable=False, unique=True, index=True)
    title = db.Column(db.String(80), nullable=False)
    data = db.Column(db.JSON, nullable=False, default=dict)
    created_by_name = db.Column(db.String(160))

    def column_total(self, cid):
        return column_total(self.data, cid)
