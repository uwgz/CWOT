from app.extensions import db
from app.models.mixins import utcnow


class SubmitOnce(db.Model):
    """A form already sent (app/utils/submit_once.py): the same form, sent twice (a double tap, a slow network),
    is saved once. Rows older than a day are removed by the daily tidy."""

    __tablename__ = "submit_once"

    key = db.Column(db.String(96), primary_key=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
