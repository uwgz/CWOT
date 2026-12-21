"""Returns: items back from a customer (R-S-03) or sent back to a supplier (R-P-04), each with its stock movement
and money back in Finance; the original sale or purchase is unchanged."""

from app.extensions import db
from app.models.mixins import TenantMixin, utcnow
from app.utils.timezones import business_today


class StockReturn(TenantMixin, db.Model):
    __tablename__ = "stock_returns"

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)               # sale | purchase
    txn_no = db.Column(db.String(12), index=True)                 # R-S-03 / R-P-04
    sale_id = db.Column(db.Integer, db.ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("stock_movements.id", ondelete="CASCADE"), index=True)
    occurred_on = db.Column(db.Date, nullable=False, default=lambda: business_today())
    reason = db.Column(db.String(200), nullable=False, default="")
    refund = db.Column(db.BigInteger, nullable=False, default=0)   # what the items are worth: the money back, all told
    # a sale not fully paid yet: the part of `refund` taken off what the customer still owed (not paid in cash)
    credited = db.Column(db.BigInteger)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    sale = db.relationship("Sale")
    purchase = db.relationship("StockMovement", foreign_keys=[purchase_id])
    user = db.relationship("User")
    lines = db.relationship("ReturnLine", back_populates="ret", cascade="all, delete-orphan", order_by="ReturnLine.id")

    @property
    def quantity(self):
        return sum(line.quantity for line in self.lines)


class ReturnLine(TenantMixin, db.Model):
    """One product of a return: how many, the money back for each, and what they cost in stock."""

    __tablename__ = "return_lines"

    id = db.Column(db.Integer, primary_key=True)
    return_id = db.Column(db.Integer, db.ForeignKey("stock_returns.id", ondelete="CASCADE"), nullable=False, index=True)
    sale_item_id = db.Column(db.Integer, db.ForeignKey("sale_items.id", ondelete="CASCADE"), index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="SET NULL"), index=True)
    product_name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.BigInteger, nullable=False, default=0)   # money back for one
    cost = db.Column(db.BigInteger, nullable=False, default=0)         # what they are worth in stock, all together

    ret = db.relationship("StockReturn", back_populates="lines")
    product = db.relationship("Product")
