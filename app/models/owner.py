"""The owners of a business, and the money between them and the business.

Every owner is a team member (their name follows the team member's). An owner either has CountWell Personal (linked,
below) or was added by an administrator (no person): money with an added owner is recorded in Finance right away.
Linking: the person asks (Personal → Accounts → Link a business, "asked"); an administrator approves (Settings →
Owners, "active") and the person gets an Investment account for their stake. Either side can end it ("ended").
Money with a linked owner: both sides confirm every transfer before anything is recorded; either side can start it.
    in   business: Owner investment (fin_in)     personal: bank → stake (+ any bank fee)
    out  business: Owner withdrawal (fin_out)    personal: stake → bank, or "Business Revenue" income (profit share)
Undo: within 30 days, one side asks and the other agrees; everything it recorded is removed on both sides.
The business only sees the person's name and email and these amounts."""
from app.extensions import db
from app.models.mixins import utcnow
from app.models.types import Cents

LINK_STATUSES = ("asked", "active", "declined", "ended")
TRANSFER_STATUSES = ("waiting_business", "waiting_person", "done", "declined", "cancelled", "undone")


class OwnerLink(db.Model):
    __tablename__ = "owner_links"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(24), nullable=False, unique=True, index=True)          # for addresses, never the id
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    person_id = db.Column(db.Integer, db.ForeignKey("personal_users.id", ondelete="CASCADE"), index=True)  # None: added
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="SET NULL"), index=True)  # added from the team
    # the person's stake: an Investment account in the business's currency, made when the business approves
    account_id = db.Column(db.Integer, db.ForeignKey("personal_accounts.id", ondelete="SET NULL"))
    status = db.Column(db.String(10), nullable=False, default="asked", index=True)
    person_name = db.Column(db.String(120), nullable=False)     # the team member's name (as they asked, until approved)
    person_email = db.Column(db.String(255))
    asked_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    decided_at = db.Column(db.DateTime(timezone=True))         # owner since
    decided_by_name = db.Column(db.String(120))                # the administrator who approved, declined or added
    ended_at = db.Column(db.DateTime(timezone=True))
    ended_by = db.Column(db.String(10))                         # person | business

    business = db.relationship("Business")
    person = db.relationship("PersonalUser")
    employee = db.relationship("Employee")
    account = db.relationship("PersonalAccount")
    transfers = db.relationship("OwnerTransfer", back_populates="link", order_by="OwnerTransfer.id.desc()")

    @property
    def is_active(self):
        return self.status == "active"

    @property
    def has_personal(self):
        return self.person_id is not None


class OwnerTransfer(db.Model):
    __tablename__ = "owner_transfers"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(24), nullable=False, unique=True, index=True)
    link_id = db.Column(db.Integer, db.ForeignKey("owner_links.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    person_id = db.Column(db.Integer, db.ForeignKey("personal_users.id", ondelete="CASCADE"), index=True)
    direction = db.Column(db.String(3), nullable=False)          # in (person → business) | out (business → person)
    kind = db.Column(db.String(10), nullable=False)              # investment | capital | profit
    status = db.Column(db.String(20), nullable=False, index=True)
    note = db.Column(db.String(200))

    # the business side, in its currency's smallest unit
    business_currency = db.Column(db.String(3), nullable=False)
    business_amount = db.Column(db.BigInteger, nullable=False)   # in: what should arrive · out: what the business sends
    business_received = db.Column(db.BigInteger)                 # in: what arrived (set when the business confirms)
    fee_payer = db.Column(db.String(10))                         # in, when less arrived: person | business

    # the personal side, in that account's currency
    person_account_id = db.Column(db.Integer, db.ForeignKey("personal_accounts.id", ondelete="SET NULL"))
    person_currency = db.Column(db.String(3))
    person_amount = db.Column(Cents())                           # in: what left the account · out: what arrived in it

    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    created_by_name = db.Column(db.String(120), nullable=False)
    decided_at = db.Column(db.DateTime(timezone=True))
    decided_by_name = db.Column(db.String(120))
    happened_on = db.Column(db.Date)                             # the day the money arrived (in: as the business said)

    # what was recorded once both sides agreed (to show them, and so nothing is recorded twice)
    business_tx_id = db.Column(db.Integer, db.ForeignKey("transactions.id", ondelete="SET NULL"))
    business_fee_tx_id = db.Column(db.Integer, db.ForeignKey("transactions.id", ondelete="SET NULL"))
    person_transfer_id = db.Column(db.Integer)                   # PersonalTransaction.transfer_id (or the income's id)
    person_fee_tx_id = db.Column(db.Integer)

    # undoing a recorded transfer, also agreed by both sides (within UNDO_DAYS): one side asks, the other agrees
    undo_asked_by = db.Column(db.String(10))                     # person | business, while waiting for the other side
    undo_asked_by_name = db.Column(db.String(120))
    undo_reason = db.Column(db.String(200))
    undo_asked_at = db.Column(db.DateTime(timezone=True))

    link = db.relationship("OwnerLink", back_populates="transfers")
    business = db.relationship("Business")
    person = db.relationship("PersonalUser")
    person_account = db.relationship("PersonalAccount")

    @property
    def is_open(self):
        return self.status in ("waiting_business", "waiting_person")

    @property
    def undo_waiting(self):
        return self.status == "done" and self.undo_asked_by is not None
