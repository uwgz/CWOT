"""CountWell Personal: notifications (the bell), one person each."""
from app.extensions import db
from app.models.mixins import utc_naive


class PersonalNotification(db.Model):
    """Something the person should know. dedupe_key: the same key never notifies twice (dismissing hides, never
    deletes). endpoint: a Flask endpoint, so links survive URL changes."""
    __tablename__ = "personal_notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    kind = db.Column(db.String(32), nullable=False)             # loan, goal, security, account, ...
    level = db.Column(db.String(10), nullable=False, default="info")  # info, success, warning, danger
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.String(400), nullable=False, default="")
    endpoint = db.Column(db.String(60))
    dedupe_key = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, default=utc_naive, nullable=False)
    read_at = db.Column(db.DateTime)        # empty while unread
    dismissed_at = db.Column(db.DateTime)   # empty while visible
    emailed_at = db.Column(db.DateTime, nullable=True)
    # sent by a business (an owner's link: money it sends, approvals …): its email carries the business's name and logo
    business_id = db.Column(db.Integer, nullable=True)

    __table_args__ = (
        db.UniqueConstraint("user_id", "dedupe_key", name="uq_personal_notifications_user_key"),
        db.Index("ix_personal_notifications_user_created", "user_id", "created_at"),
    )

    user = db.relationship("PersonalUser", back_populates="notifications")
