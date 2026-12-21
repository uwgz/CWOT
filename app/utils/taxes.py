"""Countries and taxes on receipts. Two ways, chosen in Settings → Receipts and tax (Business.tax_added):
  - inside the price (VAT countries): 18% VAT on 11,800 is 1,800, the customer pays 11,800;
  - added on top (sales tax, GST in Canada, many business-to-business sellers): 13% on 10,000 is 1,300, the customer
    pays 11,300.
Either way a sale line's line_total is what the customer pays for it, with its tax_amount inside, so totals,
payments, profit and receipts read it the same way. A sale line keeps the tax of its day (SaleItem.tax_*). A
business not registered (vat_registered) prints receipts without tax.

The rates below are where a business starts in its country; it changes, adds or removes them (any name, any
rate, a code printed on receipts). Not tax advice: check them with the tax office."""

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
    "ET": {"name": "Ethiopia", "currency": "ETB", "tax_id": "TIN",
           "rates": [("A", "VAT", 1500, True), ("Z", "Zero-rated", 0, False), ("E", "Exempt", None, False)]},
    "ZA": {"name": "South Africa", "currency": "ZAR", "tax_id": "VAT number",
           "rates": [("S", "VAT", 1500, True), ("Z", "Zero-rated", 0, False), ("E", "Exempt", None, False)]},
    "NG": {"name": "Nigeria", "currency": "NGN", "tax_id": "TIN",
           "rates": [("A", "VAT", 750, True), ("Z", "Zero-rated", 0, False), ("E", "Exempt", None, False)]},
    # 2026: 15% VAT + 2.5% NHIL + 2.5% GETFund on one base (VAT Act 2025, Act 1151)
    "GH": {"name": "Ghana", "currency": "GHS", "tax_id": "TIN",
           "rates": [("A", "VAT + levies", 2000, True), ("Z", "Zero-rated", 0, False), ("E", "Exempt", None, False)]},
    "SN": {"name": "Senegal", "currency": "XOF", "tax_id": "NINEA",
           "rates": [("A", "TVA", 1800, True), ("E", "Exonéré", None, False)]},
    "CM": {"name": "Cameroon", "currency": "XAF", "tax_id": "NIU",
           "rates": [("A", "TVA", 1925, True), ("E", "Exonéré", None, False)]},
    "MA": {"name": "Morocco", "currency": "MAD", "tax_id": "ICE",
           "rates": [("A", "TVA", 2000, True), ("B", "TVA", 1400, False), ("C", "TVA", 1000, False),
                     ("D", "TVA", 700, False), ("E", "Exonéré", None, False)]},
    "EG": {"name": "Egypt", "currency": "EGP", "tax_id": "Tax ID",
           "rates": [("A", "VAT", 1400, True), ("B", "VAT", 500, False), ("E", "Exempt", None, False)]},
    "AE": {"name": "United Arab Emirates", "currency": "AED", "tax_id": "TRN",
           "rates": [("S", "VAT", 500, True), ("Z", "Zero-rated", 0, False), ("E", "Exempt", None, False)]},
    # GST since 22 Sep 2025: 5% and 18%, 40% for luxury and harmful goods
    "IN": {"name": "India", "currency": "INR", "tax_id": "GSTIN",
           "rates": [("B", "GST", 1800, True), ("A", "GST", 500, False), ("C", "GST", 4000, False),
                     ("N", "Nil-rated", 0, False)]},
    "CN": {"name": "China", "currency": "CNY", "tax_id": "Tax ID",
           "rates": [("A", "VAT", 1300, True), ("B", "VAT", 900, False), ("C", "VAT", 600, False)]},
    "GB": {"name": "United Kingdom", "currency": "GBP", "tax_id": "VAT number",
           "rates": [("S", "VAT", 2000, True), ("R", "VAT", 500, False), ("Z", "Zero-rated", 0, False),
                     ("E", "Exempt", None, False)]},
    "FR": {"name": "France", "currency": "EUR", "tax_id": "N° TVA",
           "rates": [("A", "TVA", 2000, True), ("B", "TVA", 1000, False), ("C", "TVA", 550, False),
                     ("D", "TVA", 210, False)]},
    "BE": {"name": "Belgium", "currency": "EUR", "tax_id": "N° TVA",
           "rates": [("A", "TVA", 2100, True), ("B", "TVA", 1200, False), ("C", "TVA", 600, False)]},
    "DE": {"name": "Germany", "currency": "EUR", "tax_id": "USt-IdNr.",
           "rates": [("A", "MwSt", 1900, True), ("B", "MwSt", 700, False)]},
    "CH": {"name": "Switzerland", "currency": "CHF", "tax_id": "UID",
           "rates": [("A", "MWST", 810, True), ("B", "MWST", 260, False), ("C", "MWST", 380, False)]},
    # sales tax depends on the state, county and city: write yours (0 until then); added on top of prices
    "US": {"name": "United States", "currency": "USD", "tax_id": "Tax ID", "added": True,
           "rates": [("T", "Sales tax", 0, True), ("E", "Exempt", None, False)]},
    # GST 5% (+ PST in some provinces); HST in Ontario (13%) and the Atlantic provinces (15%)
    "CA": {"name": "Canada", "currency": "CAD", "tax_id": "BN", "added": True,
           "rates": [("G", "GST", 500, True), ("H", "HST", 1300, False), ("A", "HST", 1500, False),
                     ("E", "Exempt", None, False)]},
    "AU": {"name": "Australia", "currency": "AUD", "tax_id": "ABN",
           "rates": [("G", "GST", 1000, True), ("F", "GST-free", 0, False)]},
    "JP": {"name": "Japan", "currency": "JPY", "tax_id": "Tax ID",
           "rates": [("A", "Consumption tax", 1000, True), ("B", "Consumption tax", 800, False)]},
}
DEFAULT_COUNTRY = "RW"

# A starting list of product types, offered in Settings (the administrator adds it, then changes it as needed):
# (name, tax exempt, where it comes from). Rwanda: Law nº 049/2023 establishing VAT, Article 8, as amended by
# Law nº 009/2025 of 27/05/2025 (in force 29/05/2025). Not tax advice: check the current list with RRA.
STARTER_TYPES = {
    "RW": [
        ("General goods", False, "18% VAT: everything not exempt"),
        ("Fresh farm and livestock products", True, "Exempt: unprocessed agricultural and livestock products (VAT law, Art. 8)"),
        ("Milk processed in Rwanda", True, "Exempt: milk processed by local industries (VAT law, Art. 8)"),
        ("Medicines and health goods", True, "Exempt: health goods and medicines on the Minister's list (VAT law, Art. 8)"),
        ("Books, newspapers and journals", True, "Exempt (VAT law, Art. 8)"),
        ("Educational materials", True, "Exempt: those on the Minister's lists (VAT law, Art. 8)"),
        ("Agricultural inputs", True, "Exempt: seeds, fertilisers and others on the Minister's list (VAT law, Art. 8)"),
        ("Sanitary pads", True, "Exempt (VAT law 2023, Art. 8)"),
        ("Energy equipment (solar, gas)", True, "Exempt until 30 June 2028: equipment on the Minister's list (Law 009/2025)"),
        ("Processed food and drinks", False, "18% VAT"),
        ("Phones, SIM cards and ICT equipment", False, "18% VAT since 29 May 2025 (Law 009/2025)"),
        ("Fuel", False, "18% VAT since 29 May 2025 (Law 009/2025)"),
    ],
}


def starter_types(code):
    """[(name, tax exempt, note)] to start from in this country ([] = none known)."""
    return list(STARTER_TYPES.get(code, []))


MAX_RATE_BP = 10000           # 100.00 %


def country(code):
    return COUNTRIES.get(code or DEFAULT_COUNTRY) or COUNTRIES[DEFAULT_COUNTRY]


def country_choices():
    return sorted(((code, c["name"]) for code, c in COUNTRIES.items()), key=lambda x: x[1])


def presets(code):
    """[(code, name, rate_bp, is_default)] a business in this country starts with ([] = none known)."""
    return list(COUNTRIES.get(code, {}).get("rates", []))


def adds_tax(business):
    """True when the tax is added on top of prices (Settings → Receipts and tax); the company's, for all branches."""
    company = getattr(business, "company", business)
    return bool(getattr(company, "vat_registered", None) and getattr(company, "tax_added", None))


def added_by_default(code):
    """Whether prices usually exclude tax in this country (US sales tax, Canadian GST/HST)."""
    return bool(COUNTRIES.get(code, {}).get("added"))


def on_top(amount, rate_bp):
    """The tax added on top of a price before tax: on_top(10000, 1300) = 1300. Exempt (None) or 0% = 0."""
    if not rate_bp or not amount:
        return 0
    return (amount * rate_bp * 2 + 10000) // 20000                                # rounded half up, whole units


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


def apply(item, rate, added=False):
    """Copy the rate onto a sale line (line_total = quantity × price) and work out its tax: inside that total, or
    (added) on top of it, the line then costing that much more. Empty when no rate."""
    if rate is None:
        item.tax_code = item.tax_name = item.tax_rate_bp = item.tax_amount = None
        return
    item.tax_code, item.tax_name, item.tax_rate_bp = rate.code, rate.name, rate.rate_bp
    if added:
        item.tax_amount = on_top(item.line_total, rate.rate_bp)
        item.line_total += item.tax_amount
    else:
        item.tax_amount = inside(item.line_total, rate.rate_bp)


def added_bps(business, products):
    """{product id: rate added on top (hundredths of a %)} for the order pop-ups; empty when tax is inside prices."""
    if not adds_tax(business):
        return {}
    from app.models import TaxRate
    from app.utils.tenant import for_business
    company = business.company
    rates = for_business(TaxRate, company.id).all()
    found = {p.id: rate_for(company, p, rates) for p in products}
    return {pid: r.rate_bp for pid, r in found.items() if r is not None and r.rate_bp}


def line_total(amount, rate, added=False):
    """What a line of this amount (quantity × price) costs the customer: the same, or with its tax on top."""
    return amount + (on_top(amount, rate.rate_bp) if added and rate is not None else 0)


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
