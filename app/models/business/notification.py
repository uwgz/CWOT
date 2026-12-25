"""Alerts for one person (low stock, salaries to pay, your salary was paid)."""
from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin


class Notification(TenantMixin, TimestampMixin, db.Model):
    """An alert for one person. `key` stops the same alert being created twice for the same person."""

    __tablename__ = "notifications"
    __table_args__ = (db.UniqueConstraint("user_id", "key", name="uq_notifications_user_key"),)

    # kind -> (icon, colour) for the list
    KINDS = {
        "stock": ("box", "#ef4444"),
        "payroll": ("wallet", "#a855f7"),
        "salary": ("cash", "#10b981"),
        "account": ("key", "#3b82f6"),
        "seen": ("eye", "#3b82f6"),
        "roi": ("chart", "#10b981"),
        "document": ("folder", "#0ea5e9"),
        "payment": ("wallet", "#10b981"),
        "rental": ("key", "#10b981"),
        "subscription": ("wallet", "#a855f7"),
        "quote": ("sparkle", "#f59e0b"),
        "report": ("note", "#0ea5e9"),
        "task": ("todo", "#0d9488"),
        "info": ("bell", "#64748b"),
    }

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False, default="info")
    key = db.Column(db.String(80), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.String(400))
    link = db.Column(db.String(200))
    read_at = db.Column(db.DateTime(timezone=True), index=True)
    # Deleted by the person: hidden, but kept so the same alert isn't raised again
    deleted_at = db.Column(db.DateTime(timezone=True), index=True)

    @property
    def icon(self):
        return self.KINDS.get(self.kind, self.KINDS["info"])[0]

    @property
    def color(self):
        return self.KINDS.get(self.kind, self.KINDS["info"])[1]
