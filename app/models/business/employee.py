from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin


class Employee(TenantMixin, TimestampMixin, db.Model):
    """A staff member. Each employee also has a User (their sign-in account)."""

    __tablename__ = "employees"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), unique=True)

    first_name = db.Column(db.String(60), nullable=False)
    last_name = db.Column(db.String(60), nullable=False)
    email = db.Column(db.String(255))
    phone = db.Column(db.String(40))
    job_title = db.Column(db.String(80), nullable=False)
    start_date = db.Column(db.Date)
    salary = db.Column(db.BigInteger, nullable=False, default=0)  # monthly, smallest unit of the business currency
    status = db.Column(db.String(20), nullable=False, default="active")  # active | left
    # Org chart: the person this employee reports to (empty = top of the chart)
    manager_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="SET NULL"), index=True)

    user = db.relationship("User", backref=db.backref("employee", uselist=False), lazy="joined")   # (in the same question)
    manager = db.relationship("Employee", remote_side=[id], backref="reports")

    @property
    def ref(self):
        """In page addresses: their sign-in username (/employees/jody.d/edit); the number only if they have no account."""
        return self.user.username if self.user is not None else str(self.id)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def display_status(self):
        if self.status == "left":
            return "Left"
        if self.user is not None:
            if not self.user.is_active_account:
                return "Inactive"
            if self.user.must_change_password and self.user.last_login_at is None:
                return "Invited"
        return "Active"

    def __repr__(self):
        return f"<Employee {self.full_name}>"
