"""Business settings: the currency, confirmed once before anything with an amount is recorded (then locked)."""
from app.models import Business
from app.models.mixins import utcnow
from app.utils.audit import audit


class SettingsError(ValueError):
    pass


def confirm_currency(business, code):
    """Set (or keep) the currency and lock it. Returns (old, new). The caller commits."""
    code = (code or "").upper()
    if business.currency_locked:
        raise SettingsError(f"The currency is already set to {business.currency} and can't be changed.")
    problem = Business.currency_problem(code)
    if problem:
        raise SettingsError(problem)
    old = business.currency
    business.currency = code
    business.currency_confirmed_at = utcnow()
    audit("currency_confirmed", code if old == code else f"{old} → {code}")
    return old, code
