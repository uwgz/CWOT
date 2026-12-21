"""Product types (Settings → Receipts and tax): every product has one, and it decides the product's tax — a
tax-exempt type sells without VAT, the others with the business's default VAT, inside the price."""
from sqlalchemy import func

from app.extensions import db
from app.models import Product, ProductType, TaxRate
from app.utils.tenant import for_business

def all_types(company_id):
    return for_business(ProductType, company_id).order_by(ProductType.position, func.lower(ProductType.name)).all()


def _rates(company):
    return for_business(TaxRate, company.id).order_by(TaxRate.position, TaxRate.id).all()


def tax_rate_for(company, ptype):
    """The rate a product of this type is sold with: none when the business isn't registered for VAT; an exempt
    type, the Exempt rate (made when missing); else the default rate."""
    if not company.vat_registered or ptype is None:
        return None
    rates = _rates(company)
    if ptype.tax_exempt:
        found = next((r for r in rates if r.rate_bp is None), None)
        if found is None:
            found = TaxRate(business_id=company.id, code="", name="Exempt", rate_bp=None, position=len(rates))
            db.session.add(found)
            db.session.flush()
        return found
    return next((r for r in rates if r.is_default), None) or next((r for r in rates if r.rate_bp), None)


def vat_bp(company, ptype):
    """The VAT (hundredths of a %) inside the price of a product of this type: 0 when exempt, not registered, or
    when the tax is added on top of prices."""
    if company.tax_added:
        return 0
    rate = tax_rate_for(company, ptype)
    return (rate.rate_bp or 0) if rate else 0


def choose(company, value, new_name=""):
    """The type picked in a form (its id): only the company's own list, which administrators keep in Settings →
    Receipts and tax. Returns (type, error)."""
    value = str(value or "").strip()
    ptype = for_business(ProductType, company.id).filter(ProductType.id == int(value)).first() if value.isdigit() else None
    if ptype:
        return ptype, None
    if not for_business(ProductType, company.id).count():
        return None, "No product types yet: an administrator adds them in Settings → Receipts and tax"
    return None, "Select a product type"


def apply(product, company, ptype):
    """Give a product its type, and the tax that comes with it."""
    product.type_id = ptype.id if ptype else None
    rate = tax_rate_for(company, ptype)
    product.tax_rate_id = rate.id if rate else None


def retax(company, ptype):
    """After a type's tick changed: every product of that type takes its new tax. Past receipts don't change."""
    rate = tax_rate_for(company, ptype)
    Product.query.filter(Product.type_id == ptype.id).update({Product.tax_rate_id: rate.id if rate else None},
                                                              synchronize_session="fetch")


def retax_all(company):
    """After VAT registration or the default rate changed: every type's products take the tax that now applies."""
    for ptype in all_types(company.id):
        retax(company, ptype)


def json_list(company_id):
    return [{"id": t.id, "name": t.name, "exempt": bool(t.tax_exempt), "note": t.note or ""} for t in all_types(company_id)]
