"""Business audits (Surveys → Audits): someone the owner trusts checks the business on their behalf.

    stock       a blind count per product and location, each difference valued at cost
    cash        till, safe, mobile money and bank, against the cash the books expect
    documents   a sample of recent sales and purchases: seen / missing / wrong
    assets      the items rented out: there, and in what state
    checklist   how things are run: yes / no / not applicable

What the books said is frozen when the audit is made (`expected`); the auditor's entries go to `answers`:

    expected = {"stock": [{"id": "s1", "product_id", "sku", "name", "unit", "location_id", "location", "quantity",
                           "cost"}],
                "cash": 1250000 | None,
                "documents": [{"id": "d1", "kind": "sale" | "purchase", "no", "date", "party", "amount"}],
                "assets": [{"id": "a1", "item_id", "name", "quantity"}],
                "checklist": [{"id": "c1", "text"}]}
    answers  = {"stock": {"s1": {"count": 12, "damaged": 1, "note": ""}},
                "found": [{"name", "quantity", "note"}],
                "cash": [{"place": "Till", "amount": 125000}],
                "documents": {"d1": {"status": "seen" | "missing" | "wrong", "note": ""}},
                "assets": {"a1": {"count": 3, "condition": "good" | "worn" | "broken", "note": ""}},
                "checklist": {"c1": {"answer": "yes" | "no" | "na", "note": ""}},
                "notes": "…"}

Each audit is a job; its code (`token`) is only in its address, never shown. Auditors (Role.AUDITOR) sign in and see the open jobs; one is
given to one auditor (`assigned_id`), when it is made or later; only that auditor can pick it (`auditor_id`), and a
job given to nobody yet is seen by the auditors but can't be picked. A picked job stays theirs until they sign and send
it, which locks it.
"""
import secrets

from app.extensions import db
from app.utils.blobstore import StoredFile
from app.models.business.survey import TOKEN_LETTERS, TOKEN_LENGTH
from app.models.mixins import TenantMixin, TimestampMixin, utcnow

SECTIONS = {
    "stock": "Stock count",
    "cash": "Cash count",
    "documents": "Receipts and invoices",
    "assets": "Items for rent",
    "checklist": "How things are run",
}
DEFAULT_CHECKLIST = [
    "Is every customer given a receipt?",
    "Is cash banked or sent to mobile money every day?",
    "Is stock stored safely (dry, off the floor, locked at night)?",
    "Are prices shown and the same as in the app?",
    "Are damaged or expired products kept apart from the rest?",
    "Does only the responsible person handle the cash?",
    "Are purchases kept with their invoice?",
]


def new_token():
    return "".join(secrets.choice(TOKEN_LETTERS) for _ in range(TOKEN_LENGTH))


class BusinessAudit(TenantMixin, TimestampMixin, db.Model):
    __tablename__ = "business_audits"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    note = db.Column(db.String(600))                              # instructions for the auditor
    token = db.Column(db.String(16), nullable=False, unique=True, index=True)
    status = db.Column(db.String(10), nullable=False, default="open", index=True)   # draft | open | submitted | closed
    blind = db.Column(db.Boolean, nullable=False, default=True)  # the auditor does not see the expected quantities
    sections = db.Column(db.JSON, nullable=False, default=list)
    expected = db.Column(db.JSON, nullable=False, default=dict)
    answers = db.Column(db.JSON, nullable=False, default=dict)
    created_by_name = db.Column(db.String(160))
    # the one auditor the job is given to (empty: nobody yet), and who picked it (that auditor; theirs until sent)
    assigned_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    assigned_name = db.Column(db.String(120))
    auditor_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    started_at = db.Column(db.DateTime(timezone=True))            # the auditor picked the job
    saved_at = db.Column(db.DateTime(timezone=True))
    submitted_at = db.Column(db.DateTime(timezone=True))
    auditor_name = db.Column(db.String(120))                      # the auditor's name when they picked it (kept if removed)
    auditor_detail = db.Column(db.String(160))                    # their email, or their username
    signature = db.deferred(db.Column(StoredFile("audits/signatures", "image/png")))   # PNG, drawn on the screen (Blob)
    applied_at = db.Column(db.DateTime(timezone=True))            # stock was set to the counted quantities
    applied_by_name = db.Column(db.String(160))
    reviewed_at = db.Column(db.DateTime(timezone=True))           # an administrator read the sent audit (Mark as reviewed)
    reviewed_by_name = db.Column(db.String(160))

    business = db.relationship("Business")
    photos = db.relationship("BusinessAuditPhoto", back_populates="audit", cascade="all, delete-orphan",
                             passive_deletes=True, order_by="BusinessAuditPhoto.id")

    @property
    def is_taken(self):
        return self.auditor_id is not None

    def may_pick(self, user):
        """An auditor can pick this job now: open, not picked yet, and given to them."""
        return self.accepting and self.auditor_id is None and self.assigned_id == user.id

    @property
    def is_open(self):
        return self.status == "open"

    @property
    def accepting(self):
        """Things can still be entered: open, and the business is on."""
        return bool(self.status == "open" and self.business and self.business.is_active)

    def has(self, section):
        return section in (self.sections or [])


class BusinessAuditPhoto(TenantMixin, db.Model):
    __tablename__ = "business_audit_photos"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(16), nullable=False, unique=True, index=True)
    audit_id = db.Column(db.Integer, db.ForeignKey("business_audits.id", ondelete="CASCADE"), nullable=False, index=True)
    target = db.Column(db.String(40), nullable=False, default="general")   # "stock:s4", "cash", "documents:d2" …
    caption = db.Column(db.String(160))
    size = db.Column(db.Integer, nullable=False)
    data = db.deferred(db.Column(StoredFile("audits/photos", "image/jpeg"), nullable=False))   # JPEG, made small (Blob)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    audit = db.relationship("BusinessAudit", back_populates="photos")
