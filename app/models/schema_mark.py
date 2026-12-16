from app.extensions import db
from app.models.mixins import utcnow


class SchemaMark(db.Model):
    """Names of things done once: the schema version, each day's jobs."""

    __tablename__ = "schema_marks"

    name = db.Column(db.String(80), primary_key=True)
    done_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
