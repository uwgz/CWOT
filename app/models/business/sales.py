
from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin
from app.utils.timezones import business_today


# An order's steps (the website says "order"; the code says "sale"). Empty = handed over at the counter.
STATUSES = [("received", "Received"), ("picked", "Picked"), ("on_the_way", "On the way"), ("delivered", "Delivered")]
STATUS_LABELS = dict(STATUSES)


class Sale(TenantMixin, TimestampMixin, db.Model):
    """An order (a sale in the code): paid in full, in part or not yet, and steps Received → Picked → On the way →
    Delivered. Numbered S-INV-12."""

    __tablename__ = "sales"
    __table_args__ = (db.UniqueConstraint("business_id", "number", name="uq_sales_business_number"),
                      db.Index("ix_sales_business_sold_on", "business_id", "sold_on"))

    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.Integer, nullable=False)
    txn_no = db.Column(db.String(12), index=True)   # transaction number, e.g. S-INV-12 (app/utils/txno.py)
    customer_name = db.Column(db.String(120), nullable=False, index=True)
    sold_on = db.Column(db.Date, nullable=False, default=lambda: business_today(), index=True)
    notes = db.Column(db.String(255), nullable=False, default="")
    total = db.Column(db.BigInteger, nullable=False, default=0)  # smallest unit of the business currency (app/utils/money.py)
    paid_amount = db.Column(db.BigInteger, nullable=False, default=0)   # received so far
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    # a saved partner (order emails go to them); their name is copied to customer_name
    partner_id = db.Column(db.Integer, db.ForeignKey("partners.id", ondelete="SET NULL"), index=True)
    status = db.Column(db.String(12))                 # STATUSES; empty = handed over at the counter
    status_at = db.Column(db.DateTime(timezone=True))
    deliver_to = db.Column(db.String(200))            # the address, for a delivery

    # lazy="selectin": a list of sales gets all their lines in one more question, not one per sale
    items = db.relationship("SaleItem", back_populates="sale", cascade="all, delete-orphan", order_by="SaleItem.id",
                            lazy="selectin")
    created_by = db.relationship("User")
    partner = db.relationship("Partner")
    steps = db.relationship("OrderStep", back_populates="sale", cascade="all, delete-orphan", order_by="OrderStep.id",
                            lazy="selectin")

    @property
    def step(self):
        return self.status or "delivered"

    @property
    def step_label(self):
        return STATUS_LABELS.get(self.step, self.step)

    @property
    def pay_state(self):
        """"paid" | "part" | "unpaid"."""
        if self.pending <= 0:
            return "paid"
        return "unpaid" if self.paid <= 0 else "part"

    @property
    def email(self):
        """Where emails about this order go: its partner's email (none for a walk-in or a typed name)."""
        return self.partner.email if self.partner is not None and self.partner.email else None

    @property
    def paid(self):
        return self.paid_amount

    @property
    def pending(self):
        """Still to be paid by the customer (0 when paid in full)."""
        return max(0, self.total - self.paid)

    @property
    def invoice_no(self):
        return self.txn_no

    @property
    def ref(self):
        """In page addresses: the sale number (/sales/S-INV-12/edit)."""
        return self.invoice_no

    @property
    def price_check(self):
        """("under" | "over" | None, difference): sold below the Stock selling price (any line), above it, or at it.
        The difference is the whole sale's, e.g. -8000 = 8,000 less than at the selling prices."""
        diff, under, over = 0, False, False
        for i in self.items:
            ref = i.system_price
            if ref is None:
                continue
            diff += (i.unit_price - ref) * i.quantity
            under, over = under or i.unit_price < ref, over or i.unit_price > ref
        return ("under" if under else "over" if over else None), diff

    @property
    def taxes(self):
        """[(code, name, rate_bp, amount with its tax, tax)] — one row per tax on this sale, for the receipt."""
        rows = {}
        for i in self.items:
            if i.tax_name is None:
                continue
            key = (i.tax_code or "", i.tax_name, i.tax_rate_bp)
            amount, tax = rows.get(key, (0, 0))
            rows[key] = (amount + i.line_total, tax + (i.tax_amount or 0))
        return [(*key, amount, tax) for key, (amount, tax) in sorted(rows.items(), key=lambda r: r[0][0])]

    @property
    def tax_total(self):
        return sum(i.tax_amount or 0 for i in self.items)

    @property
    def items_summary(self):
        return ", ".join(f"{i.product_name} × {i.quantity:,}" for i in self.items)


class OrderStep(TenantMixin, db.Model):
    """One step of an order: when it was set, by whom, and whether the customer was emailed."""

    __tablename__ = "order_steps"

    id = db.Column(db.Integer, primary_key=True)
    sale_id = db.Column(db.Integer, db.ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True)
    status = db.Column(db.String(12), nullable=False)
    at = db.Column(db.DateTime(timezone=True), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    emailed_to = db.Column(db.String(120))            # empty: no email (no partner email, or email off)

    sale = db.relationship("Sale", back_populates="steps")
    user = db.relationship("User")

    @property
    def label(self):
        return STATUS_LABELS.get(self.status, self.status)


class SaleItem(TenantMixin, db.Model):
    """A line on a sale. Name and price are copied so old sales don't change if the product does."""

    __tablename__ = "sale_items"

    id = db.Column(db.Integer, primary_key=True)
    sale_id = db.Column(db.Integer, db.ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="SET NULL"), index=True)
    product_name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.BigInteger, nullable=False)
    line_total = db.Column(db.BigInteger, nullable=False)
    # the product's selling price in Stock when it was sold (to see sales below or above the price)
    list_price = db.Column(db.BigInteger)
    # The tax inside line_total on the day it was sold (app/utils/taxes.py); empty = no tax (not registered)
    tax_code = db.Column(db.String(4))
    tax_name = db.Column(db.String(40))
    tax_rate_bp = db.Column(db.Integer)              # 1800 = 18%; empty with a tax_name = exempt
    tax_amount = db.Column(db.BigInteger)

    sale = db.relationship("Sale", back_populates="items")
    product = db.relationship("Product")

    @property
    def system_price(self):
        """The Stock selling price when it was sold."""
        return self.list_price
