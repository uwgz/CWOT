"""Partners: customers, suppliers, investors, lenders … Listed on the Partners page, drawn on the Org chart, and
picked as an order's customer (order emails go to their email)."""
from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin


class Partner(TenantMixin, TimestampMixin, db.Model):
    __tablename__ = "partners"

    # type -> (icon, colour)
    TYPES = {
        "Supplier": ("box", "#f97316"),
        "Customer": ("cart", "#3b82f6"),
        "Investor": ("cash", "#10b981"),
        "Bank / lender": ("wallet", "#a855f7"),
        "Partner business": ("building", "#0ea5e9"),
        "Other": ("handshake", "#64748b"),
    }

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    kind = db.Column(db.String(30), nullable=False, default="Customer")     # (every one is a known customer)
    phone = db.Column(db.String(40))
    email = db.Column(db.String(120))
    address = db.Column(db.String(200))   # where to deliver
    note = db.Column(db.String(200))

    @property
    def reach(self):
        """Phone · email, for a table or a card."""
        return " · ".join(x for x in (self.phone, self.email) if x)

    @property
    def icon(self):
        return self.TYPES.get(self.kind, self.TYPES["Other"])[0]

    @property
    def color(self):
        return self.TYPES.get(self.kind, self.TYPES["Other"])[1]
