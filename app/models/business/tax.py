from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin
from app.utils.taxes import rate_text


class TaxRate(TenantMixin, TimestampMixin, db.Model):
    """A tax the business charges, inside its prices (app/utils/taxes.py): e.g. B · VAT · 18%.
    rate_bp is in hundredths of a % (1800 = 18%); empty = exempt. One of them is the default for new products."""

    __tablename__ = "tax_rates"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(4), nullable=False, default="")    # printed next to each item, e.g. B (RRA's EBM)
    name = db.Column(db.String(40), nullable=False)                 # VAT, Zero-rated, Exempt …
    rate_bp = db.Column(db.Integer)                                 # 1800 = 18%; empty = exempt
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    position = db.Column(db.Integer, nullable=False, default=0)

    @property
    def rate(self):
        return rate_text(self.rate_bp)

    @property
    def label(self):
        """'B · VAT 18%' / 'A · Exempt'."""
        text = self.name if self.rate_bp is None or self.name.lower() in ("exempt",) else f"{self.name} {self.rate}"
        return f"{self.code} · {text}" if self.code else text


class ProductType(TenantMixin, TimestampMixin, db.Model):
    """What kind of product it is (the company's own list, Settings → Receipts and tax), e.g. "Fresh vegetables",
    "Medicines": every product has one. A tax-exempt type sells without VAT; the others with the default VAT, inside
    the price. (An EBM/RRA connection could fill the ticks one day; until then the administrator sets them.)"""

    __tablename__ = "product_types"
    __table_args__ = (db.UniqueConstraint("business_id", "name"),)

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), nullable=False)
    tax_exempt = db.Column(db.Boolean, nullable=False, default=False)
    note = db.Column(db.String(160))                                # e.g. the law it comes from
    position = db.Column(db.Integer, nullable=False, default=0)
