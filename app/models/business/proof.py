"""Proof files for an order, purchase or Finance entry (up to PROOFS_EACH each, in Vercel Blob). Anyone who sees the
line can add; managers and administrators remove."""
from app.extensions import db
from app.models.mixins import TenantMixin, utcnow
from app.utils.blobstore import StoredFile

PROOFS_EACH = 5


class Proof(TenantMixin, db.Model):
    __tablename__ = "proofs"
    __table_args__ = (db.Index("ix_proofs_record", "business_id", "kind", "record_id"),)

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(12), nullable=False)            # order | purchase | transaction
    record_id = db.Column(db.Integer, nullable=False)          # sales.id / stock_movements.id / transactions.id
    code = db.Column(db.String(16), nullable=False, unique=True)   # in the file's address; random
    filename = db.Column(db.String(255), nullable=False)
    mime = db.Column(db.String(100), nullable=False)
    size = db.Column(db.Integer, nullable=False, default=0)
    data = db.deferred(db.Column(StoredFile("proofs"), nullable=False))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User")
