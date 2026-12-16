"""Orders: their customer (walk-in or a saved partner), their steps (Received → Picked → On the way → Delivered) and
the emails each step sends. The caller commits."""

from flask import current_app
from sqlalchemy import func

from app.extensions import db
from app.models import OrderStep, Partner
from app.models.business.sales import STATUS_LABELS, STATUSES
from app.models.mixins import utcnow
from app.routes.business.sales.services import SaleError, is_walk_in
from app.utils.money import fmt
from app.utils.tenant import scoped


def partner_named(name):
    """The saved partner with this name (any capitals), or None."""
    clean = " ".join((name or "").split()).lower()
    if not clean or is_walk_in(clean):
        return None
    return scoped(Partner).filter(func.lower(Partner.name) == clean).order_by(Partner.id).first()


def set_customer(sale, name, partner_id=None):
    """The order's customer: a saved partner (by id, or a name that matches one) or just a name, like in a notebook."""
    partner = scoped(Partner).filter(Partner.id == partner_id).first() if partner_id else None
    partner = partner or partner_named(name)
    sale.partner_id = partner.id if partner else None
    sale.customer_name = partner.name if partner else (" ".join((name or "").split()) or "Walk-in customer")
    return partner


def start(user, sale, *, deliver, deliver_to=""):
    """A new order: handed over at the counter (no steps), or a delivery that starts at Received."""
    if not deliver:
        sale.status, sale.deliver_to = None, None
        return
    sale.deliver_to = (deliver_to or "").strip()[:200] or (sale.partner.address if sale.partner else None)
    set_status(user, sale, "received", first=True)


def set_status(user, sale, status, first=False):
    """Move the order to a step, remember who and when, and email the partner (when they have an email)."""
    if status not in STATUS_LABELS:
        raise SaleError("Choose one of the steps.")
    if not first and status == sale.step:
        raise SaleError(f"{sale.invoice_no} is already {STATUS_LABELS[status].lower()}.")
    sale.status, sale.status_at = status, utcnow()
    step = OrderStep(business_id=sale.business_id, sale_id=sale.id, status=status, at=sale.status_at, user_id=user.id)
    db.session.add(step)
    db.session.flush()
    to = sale.email
    if to and current_app.config.get("ORDER_EMAILS", True):
        step.emailed_to = to
        email_step(sale, status)
    return step


# A partner pays in parts, but after each payment at least this share of the order is paid ...
MIN_PAID_SHARE = 75
# ... and what all their part-paid orders still owe together stays at or below this (in the business's currency)
MOST_OWED = 5000


def most_owed(currency):
    """MOST_OWED in the currency's smallest units (5,000 RWF, or 5,000.00 CAD)."""
    from app.utils.money import decimals
    return MOST_OWED * 10 ** decimals(currency)


def owed_elsewhere(sale):
    """What this order's partner still owes on their other orders that are already part paid."""
    from app.models import Sale
    if not sale.partner_id:
        return 0
    others = scoped(Sale).filter(Sale.partner_id == sale.partner_id, Sale.id != sale.id,
                                 Sale.paid_amount > 0, Sale.paid_amount < Sale.total)
    return sum(o.total - o.paid_amount for o in others)


def check_pay(sale, amount, currency):
    """A payment from a partner: after it, at least 75% of the order is paid, and what they still owe (this order and
    their other part-paid ones) is at most 5,000. Raises SaleError with what would be enough."""
    if amount <= 0:
        raise SaleError("Enter how much they paid.", "amount")
    left = sale.pending - amount
    if left <= 0:
        return
    need_share = -(-sale.total * MIN_PAID_SHARE // 100) - sale.paid          # to reach 75% (rounded up)
    room = most_owed(currency) - owed_elsewhere(sale)                         # what can still be owed
    need_limit = sale.pending - max(0, room)
    need = max(need_share, need_limit, 0)
    if amount < need:
        why = (f"at least {MIN_PAID_SHARE}% of the order must be paid" if need == need_share
               else f"{sale.customer_name} can owe at most {fmt(most_owed(currency), currency, True)}")
        raise SaleError(f"Too little: {why}. Receive at least {fmt(need, currency, True)} now "
                        f"(or all {fmt(sale.pending, currency, True)}).", "amount")


# ---------------------------------------------------------------- the emails
STEP_WORDS = {
    "received": ("Your order {no} is received", "{business} has your order and is getting it ready."),
    "picked": ("Your order {no} is picked", "Your items are picked and packed."),
    "on_the_way": ("Your order {no} is on the way", "Your order has left {business} and is on its way to you."),
    "delivered": ("Your order {no} is delivered", "Your order was delivered. Thank you for buying from {business}."),
}


def email_step(sale, status):
    """One short email in the business's name: what happened, the items, the total and what is still to pay."""
    from app.models import Business
    from app.utils.mail import send_email

    business = db.session.get(Business, sale.business_id)
    company = business.company
    cur = business.currency
    title, line = STEP_WORDS[status]
    words = {"no": sale.invoice_no, "business": company.name}
    rows = [("Order", sale.invoice_no, True), ("Items", sale.items_summary), ("Total", fmt(sale.total, cur, True))]
    if sale.pending:
        rows.append(("Still to pay", fmt(sale.pending, cur, True)))
    else:
        rows.append(("Payment", "Paid"))
    if sale.deliver_to:
        rows.append(("Deliver to", sale.deliver_to))
    steps = " → ".join(("✔ " if i <= [k for k, _ in STATUSES].index(status) else "") + label
                       for i, (k, label) in enumerate(STATUSES))
    send_email(sale.email, title.format(**words), business=company, title=title.format(**words),
               intro=line.format(**words), rows=rows, note=steps, tone="success" if status == "delivered" else "info",
               footer_quote=False)
