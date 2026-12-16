"""Countries and taxes on receipts. Taxes are inside prices (18% VAT on 11,800 is 1,800); a sale line keeps the tax
of its day (SaleItem.tax_*). A business not registered (vat_registered) prints receipts without tax."""

# countries: name, usual currency, the tax number's name, and starting rates (code, name, hundredths of a % or None
# = exempt, default); changed in Settings → Receipts and tax
COUNTRIES = {
    "RW": {"name": "Rwanda", "currency": "RWF", "tax_id": "TIN",
           # RRA's EBM categories: A exempt, B 18%, C zero-rated
           "rates": [("B", "VAT", 1800, True), ("C", "Zero-rated", 0, False), ("A", "Exempt", None, False)],
           # Only receipts from RRA's EBM count as tax invoices for VAT-registered businesses
           "not_official": "This is not an EBM tax invoice."},
    "KE": {"name": "Kenya", "currency": "KES", "tax_id": "KRA PIN",
           "rates": [("A", "VAT", 1600, True), ("Z", "Zero-rated", 0, False), ("E", "Exempt", None, False)],
           "not_official": "This is not an eTIMS tax invoice."},
    "UG": {"name": "Uganda", "currency": "UGX", "tax_id": "TIN",
           "rates": [("A", "VAT", 1800, True), ("Z", "Zero-rated", 0, False), ("E", "Exempt", None, False)],
           "not_official": "This is not an EFRIS tax invoice."},
    "TZ": {"name": "Tanzania", "currency": "TZS", "tax_id": "TIN",
           "rates": [("A", "VAT", 1800, True), ("Z", "Zero-rated", 0, False), ("E", "Exempt", None, False)],
           "not_official": "This is not an EFD tax invoice."},
    "BI": {"name": "Burundi", "currency": "BIF", "tax_id": "NIF",
           "rates": [("A", "TVA", 1800, True), ("E", "Exonéré", None, False)]},
    "CD": {"name": "DR Congo", "currency": "CDF", "tax_id": "NIF",
           "rates": [("A", "TVA", 1600, True), ("E", "Exonéré", None, False)]},
    "ET": {"name": "Ethiopia", "currency": "ETB", "tax_id": "TIN"},
    "ZA": {"name": "South Africa", "currency": "ZAR", "tax_id": "VAT number"},
    "NG": {"name": "Nigeria", "currency": "NGN", "tax_id": "TIN"},
    "GH": {"name": "Ghana", "currency": "GHS", "tax_id": "TIN"},
    "SN": {"name": "Senegal", "currency": "XOF", "tax_id": "NINEA"},
    "CM": {"name": "Cameroon", "currency": "XAF", "tax_id": "NIU"},
    "MA": {"name": "Morocco", "currency": "MAD", "tax_id": "ICE"},
    "EG": {"name": "Egypt", "currency": "EGP", "tax_id": "Tax ID"},
    "AE": {"name": "United Arab Emirates", "currency": "AED", "tax_id": "TRN"},
    "IN": {"name": "India", "currency": "INR", "tax_id": "GSTIN"},
    "CN": {"name": "China", "currency": "CNY", "tax_id": "Tax ID"},
    "GB": {"name": "United Kingdom", "currency": "GBP", "tax_id": "VAT number"},
    "FR": {"name": "France", "currency": "EUR", "tax_id": "N° TVA"},
    "BE": {"name": "Belgium", "currency": "EUR", "tax_id": "N° TVA"},
    "DE": {"name": "Germany", "currency": "EUR", "tax_id": "USt-IdNr."},
    "CH": {"name": "Switzerland", "currency": "CHF", "tax_id": "UID"},
    "US": {"name": "United States", "currency": "USD", "tax_id": "Tax ID"},
    "CA": {"name": "Canada", "currency": "CAD", "tax_id": "BN"},
    "AU": {"name": "Australia", "currency": "AUD", "tax_id": "ABN"},
    "JP": {"name": "Japan", "currency": "JPY", "tax_id": "Tax ID"},
}
DEFAULT_COUNTRY = "RW"
MAX_RATE_BP = 10000           # 100.00 %


def country(code):
    return COUNTRIES.get(code or DEFAULT_COUNTRY) or COUNTRIES[DEFAULT_COUNTRY]


def country_choices():
    return sorted(((code, c["name"]) for code, c in COUNTRIES.items()), key=lambda x: x[1])


def presets(code):
    """[(code, name, rate_bp, is_default)] a business in this country starts with ([] = none known)."""
    return list(COUNTRIES.get(code, {}).get("rates", []))


def inside(amount, rate_bp):
    """The tax inside a price that already includes it: inside(11800, 1800) = 1800. Exempt (None) or 0% = 0."""
    if not rate_bp or not amount:
        return 0
    return (amount * rate_bp * 2 + (10000 + rate_bp)) // ((10000 + rate_bp) * 2)     # rounded half up, whole units


def rate_text(rate_bp):
    """1800 -> '18%', 750 -> '7.5%', 0 -> '0%', None -> 'Exempt'."""
    if rate_bp is None:
        return "Exempt"
    return f"{rate_bp / 100:.2f}".rstrip("0").rstrip(".") + "%"


def parse_rate(text):
    """'18' / '18%' / '7.5' -> hundredths of a % (1800 / 750). Raises ValueError."""
    from decimal import Decimal, InvalidOperation

    value = (text or "").strip().rstrip("%").strip().replace(",", ".")
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError("Enter the rate as a number, e.g. 18")
    if not number.is_finite() or number < 0 or number > 100:
        raise ValueError("The rate must be between 0 and 100")
    bp = number * 100
    if bp != bp.to_integral_value():
        raise ValueError("Use at most 2 decimals")
    return int(bp)


def rate_for(business, product, rates=None):
    """The TaxRate a product is sold with: its own, else the business's default. None when the business
    isn't registered for tax or has no rate. `rates`: the business's rates when already loaded."""
    if not getattr(business, "vat_registered", None):
        return None
    if rates is None:
        from app.models import TaxRate
        rates = TaxRate.query.filter_by(business_id=business.id).all()
    by_id = {r.id: r for r in rates}
    own = by_id.get(getattr(product, "tax_rate_id", None)) if product is not None else None
    return own or next((r for r in rates if r.is_default), None)


def apply(item, rate):
    """Copy the rate onto a sale line and work out the tax inside its total (empty when no rate)."""
    if rate is None:
        item.tax_code = item.tax_name = item.tax_rate_bp = item.tax_amount = None
        return
    item.tax_code, item.tax_name, item.tax_rate_bp = rate.code, rate.name, rate.rate_bp
    item.tax_amount = inside(item.line_total, rate.rate_bp)


def start(business, code=None):
    """Give a business its country's rates, when it has none yet. Returns how many were added."""
    from app.extensions import db
    from app.models import TaxRate

    if TaxRate.query.filter_by(business_id=business.id).count():
        return 0
    rows = presets(code or business.country or DEFAULT_COUNTRY)
    for position, (tcode, name, bp, default) in enumerate(rows):
        db.session.add(TaxRate(business_id=business.id, code=tcode, name=name, rate_bp=bp, is_default=default,
                               position=position))
    return len(rows)
