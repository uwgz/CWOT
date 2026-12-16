"""What changed on an order or purchase that isn't kept elsewhere (edits, customer changes, removed payments).
Steps, payments and returns are read from their own records (app/utils/history.py)."""
from app.extensions import db
from app.models.mixins import TenantMixin, utcnow


class RecordEvent(TenantMixin, db.Model):
    __tablename__ = "record_events"
    __table_args__ = (db.Index("ix_record_events_record", "business_id", "kind", "record_id"),)

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(12), nullable=False)          # order | purchase
    record_id = db.Column(db.Integer, nullable=False)        # sales.id / stock_movements.id
    action = db.Column(db.String(20), nullable=False)        # edited | customer | payment_removed
    before = db.Column(db.String(200))
    after = db.Column(db.String(200))
    note = db.Column(db.String(200))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User")
