from app.extensions import db
from app.models.mixins import TenantMixin


class TxnCounter(TenantMixin, db.Model):
    """The last transaction number given out, per company and prefix (app/utils/txno.py)."""

    __tablename__ = "txn_counters"
    __table_args__ = (db.UniqueConstraint("business_id", "prefix", name="uq_txn_counters_business_prefix"),)

    id = db.Column(db.Integer, primary_key=True)
    prefix = db.Column(db.String(5), nullable=False)
    last = db.Column(db.Integer, nullable=False, default=0)
