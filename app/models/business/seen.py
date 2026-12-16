""""Seen" marks: an administrator ticks the eye on a sale, stock purchase or money entry to say they've checked it."""
from app.extensions import db
from app.models.mixins import TenantMixin, utcnow


class SeenMark(TenantMixin, db.Model):
    """A record an administrator has seen (kind: sale | purchase | transaction | salary). No row = not seen."""

    __tablename__ = "seen_marks"
    __table_args__ = (db.UniqueConstraint("business_id", "kind", "record_id", name="uq_seen_marks_record"),)

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False)
    record_id = db.Column(db.Integer, nullable=False, index=True)
    seen_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    seen_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    seen_by = db.relationship("User")
