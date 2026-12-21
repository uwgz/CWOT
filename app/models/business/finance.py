
from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin
from app.utils.timezones import business_today

# Transaction.kind. The kind carries the direction; profit treats each kind its own way (finance/rules.py).
#   sale      money for an order (made by Orders: when it is made, and each later payment); its sales count in profit
#   income    other money in, typed in Finance (Add income: service fees, rent received, interest…)
#   stock     goods bought to sell (and production costs): cost of goods sold when they sell
#   property  equipment or rental property: cash the day it is paid, profit through its depreciation
#   deprec    one month's depreciation of one property (finance/depreciation.py): profit only, no money moves
#   fin_in / fin_out    owner & loans: cash, never profit
#   refund / refund_in  to a customer (lowers sales) / from a supplier (undoes a purchase)
KINDS = ("sale", "income", "expense", "salary", "stock", "property", "deprec", "fin_in", "fin_out", "refund", "refund_in")
NO_CASH_KINDS = ("deprec",)
MONEY_IN_KINDS = ("sale", "income", "fin_in", "refund_in")
MONEY_OUT_KINDS = tuple(k for k in KINDS if k not in MONEY_IN_KINDS + NO_CASH_KINDS)
KIND_LABELS = {"sale": "Sale", "income": "Income", "expense": "Expense", "salary": "Salary", "stock": "Stock", "property": "Property",
               "deprec": "Depreciation", "fin_in": "Owner & loans", "fin_out": "Owner & loans", "refund": "Refund",
               "refund_in": "Refund"}

EXPENSE_CATEGORIES = ["Rent & utilities", "Transport & fuel", "Repairs & maintenance", "Marketing", "Office supplies",
                      "Taxes & fees", "Insurance", "Loan interest", "Loan repayment", "Other"]
INCOME_CATEGORIES = ["Service fees", "Rental income", "Interest", "Grants & donations", "Loan received", "Other"]
FINANCING_IN = {"Loan received"}            # owner money: only through Finance → Owners (app/utils/owners.py)
FINANCING_OUT = {"Loan repayment"}


def money_in(kind):
    return kind in MONEY_IN_KINDS


def moves_cash(kind):
    return kind not in NO_CASH_KINDS


def kind_for(direction, category):
    """The kind of an entry typed in Finance ("income" or "expense"): owner & loans categories have their own."""
    if category in FINANCING_IN:
        return "fin_in"
    if category in FINANCING_OUT:
        return "fin_out"
    return direction


class Transaction(TenantMixin, TimestampMixin, db.Model):
    """Money in or out. amount is positive, in the currency's smallest unit; kind gives the direction.
    Entries made by other pages (orders, stock, salaries …) point back with source / source_id."""

    __tablename__ = "transactions"
    __table_args__ = (db.Index("ix_transactions_business_date", "business_id", "occurred_on"),
                      db.Index("ix_transactions_source", "source", "source_id"))

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False, index=True)  # KINDS
    category = db.Column(db.String(40), nullable=False)
    description = db.Column(db.String(200), nullable=False)
    amount = db.Column(db.BigInteger, nullable=False)
    party = db.Column(db.String(120))  # paid to / received from
    occurred_on = db.Column(db.Date, nullable=False, default=lambda: business_today(), index=True)
    source = db.Column(db.String(30))  # manual | sale | stock_movement | salary_payment | rental | rental_purchase
    source_id = db.Column(db.Integer)
    txn_no = db.Column(db.String(12), index=True)   # INC-07, … (app/utils/txno.py)
    # property: its useful life (empty = 36); an expense paid ahead: the months it covers, from covers_from
    useful_months = db.Column(db.Integer)
    covers_from = db.Column(db.Date)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))

    created_by = db.relationship("User")


class FinanceSettings(TenantMixin, db.Model):
    """"How much loss can we afford?": cash and debts as counted at cash_set_at (entries since are added on)."""

    __tablename__ = "finance_settings"
    __table_args__ = (db.UniqueConstraint("business_id", name="uq_finance_settings_business"),)

    DEFAULT_RESERVE_MONTHS = 3     # running costs + salaries kept untouched
    DEFAULT_TARGET_MONTHS = 12     # months to become profitable

    id = db.Column(db.Integer, primary_key=True)
    cash_on_hand = db.Column(db.BigInteger, nullable=False, default=0)   # bank + mobile money + cash
    debts = db.Column(db.BigInteger, nullable=False, default=0)
    cash_set_at = db.Column(db.DateTime(timezone=True), nullable=False)
    reserve_months = db.Column(db.Integer, nullable=False, default=DEFAULT_RESERVE_MONTHS)
    target_months = db.Column(db.Integer, nullable=False, default=DEFAULT_TARGET_MONTHS)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
