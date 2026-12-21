"""CountWell Personal: accounts, transactions, loans and the savings goal."""

from app.extensions import db
from app.models.types import Cents
from app.models.mixins import ValueEnum, enum_col
from app.utils.money import round_to_cents   # 2 decimals, halves up (round() gives 2.675 → 2.67)
from app.utils.timezones import personal_today


class AccountType(ValueEnum):
    SAVINGS = "savings"
    INVESTMENT = "investment"
    CREDIT = "credit"
    CHEQUING = "chequing"
    CASH = "cash"          # the "Cash in hand" account every person starts with


class TransactionType(ValueEnum):
    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"
    LOAN = "loan"          # cash that moved because of a loan: it changes a balance but is not income or an expense


class RecurringFrequency(ValueEnum):
    WEEKLY = "weekly"
    BIWEEKLY = "biweekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class LoanStatus(ValueEnum):
    ACTIVE = "active"
    OVERDUE = "overdue"
    SETTLED = "settled"


class LoanDirection(ValueEnum):
    LENT = "lent"
    BORROWED = "borrowed"


# The categories offered in the Add transaction pop-up: {kind: {key: label}}. The label is what is saved.
FINANCIAL_CATEGORIES = {
    "income": {
        "salary": "Salary",
        "freelance": "Freelance & Contract Work",
        "business_revenue": "Business Revenue",
        "investments": "Investments & Capital Gains",
        "dividends": "Dividends",
        "rental_income": "Rental Income",
        "gifts": "Gifts & Remittances",
        "tax_refunds": "Tax Refunds",
        "grants": "Grants & Scholarships",
        "interest": "Interests Earned",
        "product_sales": "Product Sales",
        "other_income": "Other Income",
    },
    "expense": {
        "groceries": "Groceries",
        "food_dining": "Food & Dining",
        "rent_mortgage": "Rent & Mortgage",
        "utilities_core": "Utilities (Water, Electricity, Gas)",
        "utilities_telecom": "Internet & Phone Services",
        "transportation_fuel": "Transportation & Fuel",
        "public_transit": "Public Transit & Rideshare",
        "entertainment": "Entertainment & Leisure",
        "subscriptions": "Streaming Services & Subscriptions",
        "healthcare": "Healthcare & Medical Insurance",
        "pharmacy": "Pharmacies & Medications",
        "education": "Education & Tuition",
        "property_maintenance": "Property Operations & Maintenance",
        "auto_insurance_repairs": "Automobile Insurance & Repairs",
        "clothing": "Apparel & Clothing",
        "personal_care_fitness": "Personal Care & Fitness",
        "donations": "Gifts & Donations",
        "business_supplies": "Business Supplies & Equipment",
        "bank_fees": "Administrative Fees & Bank Charges",
        "taxes_paid": "Taxes Paid",
        "travel_lodging": "Travel & Lodging",
        "other_expense": "Other Expense",
    },
    "transfer": {
        "internal_transfer": "Internal Account Transfer",
    },
}
OTHER_INCOME = FINANCIAL_CATEGORIES["income"]["other_income"]
OTHER_EXPENSE = FINANCIAL_CATEGORIES["expense"]["other_expense"]
LOAN_CATEGORY = "Loan"


class PersonalAccount(db.Model):
    __tablename__ = "personal_accounts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    type = db.Column(enum_col(AccountType), nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    opening = db.Column(Cents(), nullable=False, default=0.0)
    last_four = db.Column(db.String(12), nullable=False)

    user = db.relationship("PersonalUser", back_populates="accounts")
    transactions = db.relationship("PersonalTransaction", back_populates="account", cascade="all, delete-orphan")


class PersonalTransaction(db.Model):
    __tablename__ = "personal_transactions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey("personal_accounts.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, default=lambda: personal_today())
    amount = db.Column(Cents(), nullable=False)  # signed: income > 0, expense < 0
    type = db.Column(enum_col(TransactionType), nullable=False)
    category = db.Column(db.String(120))
    note = db.Column(db.String(255), nullable=False)
    transfer_id = db.Column(db.Integer, index=True)  # both legs of a transfer share this id
    is_recurring = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    recur_freq = db.Column(enum_col(RecurringFrequency))  # weekly, biweekly, monthly, yearly (only used while is_recurring)
    # the loan this cash belongs to (when type is 'loan'); emptied if the loan is deleted
    loan_id = db.Column(db.Integer, db.ForeignKey("personal_loans.id", ondelete="SET NULL", name="fk_personal_transactions_loan_id"), index=True)

    # the ledger and the dashboard always read one user's rows newest first
    __table_args__ = (db.Index("ix_personal_transactions_user_date", "user_id", "date"),)

    user = db.relationship("PersonalUser", back_populates="transactions")
    account = db.relationship("PersonalAccount", back_populates="transactions")


class PersonalLoan(db.Model):
    __tablename__ = "personal_loans"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    person = db.Column(db.String(120), nullable=False)
    direction = db.Column(enum_col(LoanDirection), nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    principal = db.Column(Cents(), nullable=False)
    rate = db.Column(db.Float, default=0.0)
    start_date = db.Column(db.Date, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    status = db.Column(enum_col(LoanStatus), nullable=False, default=LoanStatus.ACTIVE)
    # repaid so far, interest included; the loan closes once this reaches total_due
    paid = db.Column(Cents())

    user = db.relationship("PersonalUser", back_populates="loans")

    @property
    def repaid(self):
        return self.status == LoanStatus.SETTLED

    @property
    def paid_so_far(self):
        return self.paid or 0

    @property
    def total_due(self):
        """What is owed in all: the amount plus its interest (the rate is for the whole loan, not per year)."""
        return round_to_cents(self.principal * (1 + (self.rate or 0) / 100))

    @property
    def left(self):
        """Still to pay, interest included (0 once it is paid, or more than paid)."""
        return 0 if self.repaid else max(round_to_cents(self.total_due - self.paid_so_far), 0)

    @property
    def outstanding(self):
        """What still counts in net worth: the amount lent or borrowed minus what came back (interest not counted)."""
        return 0 if self.repaid else max(round_to_cents(self.principal - self.paid_so_far), 0)

    @property
    def effective_status(self):
        """ACTIVE becomes OVERDUE automatically once the due date has passed."""
        if self.status == LoanStatus.ACTIVE and self.due_date and self.due_date < personal_today(self.user):
            return LoanStatus.OVERDUE
        return self.status


class PersonalGoal(db.Model):
    __tablename__ = "personal_goals"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    amount = db.Column(Cents(), nullable=False)
    created_on = db.Column(db.Date, default=lambda: personal_today(), nullable=False)
    completed_on = db.Column(db.Date)  # empty while the goal is still active

    # False: measured against net worth (accounts, properties, loans). True: account balances only
    cash_only = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # optional: the date the person wants to reach it by (AI suggests plans towards it; empty: as soon as possible)
    target_date = db.Column(db.Date)

    user = db.relationship("PersonalUser", back_populates="goals")
