"""Payment details: where money can be sent (bank, MoMo, PayPal …), for the business or one person. The number is
encrypted (app/utils/secretbox.py); others see only "MoMo •••• 4821". Saving needs the password and an emailed code."""
from app.extensions import db
from app.models.mixins import TenantMixin, utcnow

KINDS = ["Bank", "MoMo", "e-Cash"]           # always offered; each business adds its own by typing them


class PaymentDetail(TenantMixin, db.Model):
    __tablename__ = "payment_details"

    id = db.Column(db.Integer, primary_key=True)
    # whose it is: an employee, or a signed-in person without an employee record; neither = the business itself
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind = db.Column(db.String(40), nullable=False)          # Bank | MoMo | e-Cash | anything typed (PayPal …)
    number_secret = db.Column(db.Text, nullable=False)       # encrypted (app/utils/secretbox.py)
    shown = db.Column(db.String(40), nullable=False)          # what others may see: "•••• 4821"
    holder = db.Column(db.String(120))                        # the name on the account, if given
    confirmed = db.Column(db.Boolean, nullable=False, default=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    employee = db.relationship("Employee")
    user = db.relationship("User", foreign_keys=[user_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    @property
    def label(self):
        """"MoMo •••• 4821": safe to show anyone who may see the line (and to put in a salary's description)."""
        return f"{self.kind} {self.shown}"
