"""Find records from their address name (.ref): business username, employee username, sale number (S-INV-12)."""
import re

from flask import abort

from app.extensions import db
from app.models import Business, Employee, Product, Sale, User
from app.utils.tenant import scoped

_NUMBER = re.compile(r"^S-INV-(\d{2,})$", re.IGNORECASE)


def business_or_404(ref):
    ref = (ref or "").strip().lower()
    business = Business.query.filter_by(username=ref).first()
    if business is None and ref.isdigit():
        business = db.session.get(Business, int(ref))
    if business is not None and business.parent_id is not None:     # a branch is reached through its company
        abort(404)
    return business or abort(404)


def product_or_404(ref):
    product = scoped(Product).filter(Product.sku == (ref or "").strip().upper()).first()
    return product or abort(404)


def employee_or_404(ref):
    ref = (ref or "").strip()
    user = scoped(User).filter(User.username == ref.lower()).first()
    employee = scoped(Employee).filter(Employee.user_id == user.id).first() if user else None
    if employee is None and ref.isdigit():
        employee = scoped(Employee).filter(Employee.id == int(ref)).first()
    return employee or abort(404)


def sale_or_404(ref):
    n = _NUMBER.match((ref or "").strip())
    sale = scoped(Sale).filter(Sale.txn_no == f"S-INV-{n.group(1)}").first() if n else None
    return sale or abort(404)
