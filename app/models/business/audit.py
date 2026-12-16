from app.extensions import db
from app.models.mixins import TenantMixin, utcnow


class AuditLog(TenantMixin, db.Model):
    """Who did what, and when. Written by app.utils.audit.audit()."""

    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action = db.Column(db.String(64), nullable=False)
    details = db.Column(db.Text, default="")
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)
