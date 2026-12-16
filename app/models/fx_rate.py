from app.extensions import db
from app.models.mixins import utcnow


class FxRate(db.Model):
    """Today's exchange rate of one currency for CountWell Personal: how much of it one Canadian dollar buys
    (app/utils/fx.py refreshes them once a day; config.CAD_TO_OTHERS is the fallback)."""

    __tablename__ = "fx_rates"

    code = db.Column(db.String(3), primary_key=True)
    per_cad = db.Column(db.Float, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
