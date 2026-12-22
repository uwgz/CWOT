"""Orders: their customer (walk-in or a saved partner), their steps (Received → Picked → On the way → Delivered) and
the emails each step sends. The caller commits."""

from flask import current_app
from sqlalchemy import func

from app.extensions import db
from app.models import OrderStep, Partner
from app.models.business.sales import STATUS_LABELS, STATUSES
from app.models.mixins import utcnow
from app.routes.business.sales.services import SaleError, is_walk_in
from app.utils.locks import locked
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
    if not sale.partner_id:                 # a walk-in order is handed over at the counter: no steps
        raise SaleError(f"{sale.invoice_no} is a walk-in order, handed over at the counter: it has no steps.")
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


# A walk-in customer pays in full. A known customer (Customers) may leave part to pay later: at most CREDIT_SHARE % of
# the order, and at most CREDIT_MOST owed on all their orders together. Settings → Known customers changes both.
CREDIT_SHARE = 25
CREDIT_MOST = 5000          # in the business's currency


def credit_terms(business):
    """(% of an order that may be left to pay, most a customer may owe in all, in smallest units): the company's, for
    all its branches."""
    from app.utils.money import decimals
    company = business.company
    share = CREDIT_SHARE if company.credit_share is None else company.credit_share
    most = CREDIT_MOST * 10 ** decimals(business.currency) if company.credit_most is None else company.credit_most
    return share, most


def owed_by(partner_id, but=None):
    """What a customer still owes on their orders (but: leave this order out)."""
    from app.models import Sale
    if not partner_id:
        return 0
    q = scoped(Sale).filter(Sale.partner_id == partner_id, Sale.paid_amount < Sale.total)
    if but is not None:
        q = q.filter(Sale.id != but.id)
    return sum(o.total - o.paid_amount for o in q)


def owed_by_all(business_id):
    """{customer id: what they still owe on their orders}, in one question."""
    from app.models import Sale
    rows = (db.session.query(Sale.partner_id, func.sum(Sale.total - Sale.paid_amount))
            .filter(Sale.business_id == business_id, Sale.partner_id.isnot(None), Sale.paid_amount < Sale.total)
            .group_by(Sale.partner_id))
    return {pid: int(owed or 0) for pid, owed in rows}


def check_credit(sale, business, now=0, field="paid_now"):
    """sale as it will be (now: what is being received at this step, already counted in it). Raises SaleError with
    what would be enough when too much is left to pay."""
    left = sale.pending
    if left <= 0:
        return
    if not sale.partner_id:
        raise SaleError("A walk-in customer pays in full. To pay later, choose a known customer.", field)
    customer = db.session.get(Partner, sale.partner_id)
    if customer is None or locked(customer) is None:          # two orders for them at once: one waits for the other
        raise SaleError("This customer was just removed. Choose another one.", "customer")
    share, most = credit_terms(business)
    room = max(0, min(sale.total * share // 100, most - owed_by(sale.partner_id, but=sale)))
    if left <= room:
        return
    cur = business.currency
    why = (f"at most {share}% of the order can be paid later" if room == sale.total * share // 100
           else f"{sale.customer_name} can owe at most {fmt(most, cur, True)} in all")
    raise SaleError(f"Too little: {why}. Receive at least {fmt(now + left - room, cur, True)} now "
                    f"(or all {fmt(now + left, cur, True)}).", field)


def check_pay(sale, amount, business):
    """A payment from a customer on an order: after it, the order keeps to the known-customer limits."""
    if amount <= 0:
        raise SaleError("Enter how much they paid.", "amount")
    if amount >= sale.pending:
        return
    sale.paid_amount += amount
    try:
        check_credit(sale, business, now=amount, field="amount")
    finally:
        sale.paid_amount -= amount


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
    attached = [receipt_attachment(sale, business)] if status == "received" else []      # the order is made: its receipt
    attached = [a for a in attached if a]
    send_email(sale.email, title.format(**words), business=company, title=title.format(**words),
               intro=line.format(**words), rows=rows, note=steps, tone="success" if status == "delivered" else "info",
               footer_quote=False, attachments=attached,
               after=["Your receipt is attached (PDF)."] if attached else [])


def receipt_attachment(sale, business):
    """("Receipt S-INV-12.pdf", bytes, "application", "pdf"): the 58 mm receipt (sales/receipt_pdf.py), or None."""
    from app.models.mixins import as_utc, utcnow
    from app.routes.business.sales.receipt_pdf import receipt_pdf
    from app.routes.business.sales.services import sale_payments
    from app.utils.timezones import business_zone, zone

    try:
        tz = zone(business_zone(business))
        made = as_utc(sale.created_at or utcnow()).astimezone(tz)
        data = receipt_pdf(sale, business, made=made, sent=utcnow().astimezone(tz), payments=sale_payments(sale))
    except Exception:  # noqa: BLE001 - the email still goes, without its receipt
        current_app.logger.exception("Receipt PDF for %s failed", sale.invoice_no)
        return None
    return (f"Receipt {sale.invoice_no}.pdf", data, "application", "pdf")
