"""Property (Stock › Property): rental items and business equipment. Buying either is a Finance entry of kind
"property", spread over its useful life by monthly depreciation entries in Finance (finance/depreciation.py).

    equipment:  used up so far = depreciation of the months that are over (the same as those entries);  value now = cost − used up so far
    rental:     earned so far = rent − the item's expenses;  paid back % = earned ÷ cost × 100
                break-even = the first day earned reaches cost;  estimate = what's missing ÷ average month

The caller commits."""

from sqlalchemy import func

from app.extensions import db
from app.models import RentalItem, Role, Transaction, User
from app.models.business.finance import EXPENSE_CATEGORIES
from app.models.business.rental import KINDS, RATE_UNITS
from app.models.subscription import add_months, month_key, month_label
from app.routes.business.finance import depreciation
from app.routes.business.notifications.services import LINKS, notify
from app.utils.money import fmt
from app.utils.tenant import for_business
from app.utils.money import round_to_whole_units
from app.utils.timezones import business_today

RENT, PURCHASE = "rental", "rental_purchase"
DEFAULT_MONTHS = 36      # a rental item's cost is spread over 3 years in profit (depreciation)
EXPENSE_CHOICES = [c for c in EXPENSE_CATEGORIES if c != "Loan repayment"]
CATEGORY = {"rental": "Rental property", "equipment": "Equipment"}      # the Finance category of buying one


class RentalError(ValueError):
    """field: which box the message belongs to."""

    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def _clean(text, limit):
    return " ".join((text or "").split())[:limit]


# ---- items --------------------------------------------------------------------------------------

def _purchase_words(item):
    many = f" ({item.quantity:,})" if item.quantity > 1 else ""
    return (f"Equipment: {item.name}" if item.is_equipment else f"Bought for renting: {item.name}") + many


def save_item(user, item=None, *, name, quantity, rate, rate_unit, cost, acquired_on, note=None, paid_now=False,
              useful_months=None, kind="rental"):
    """Add (item=None) or change property. kind: rental | equipment. paid_now (new items): record the purchase in
    Finance on the day it was bought."""
    kind = kind if kind in KINDS else "rental"
    name = _clean(name, 120)
    if not name:
        raise RentalError("Give it a name, e.g. Laptop, Plastic chairs", "name")
    if kind == "equipment":
        rate, rate_unit = 0, "day"                     # equipment isn't rented out
    elif rate_unit not in RATE_UNITS:
        raise RentalError("Choose how the rent is charged.", "rate_unit")
    if kind == "equipment" and not cost:
        raise RentalError("Enter what it cost.", "cost")
    if useful_months is not None and not 1 <= useful_months <= 600:
        raise RentalError("Between 1 month and 50 years.", "useful_years")
    if quantity < 1:
        raise RentalError("You own at least 1.", "quantity")
    if acquired_on and acquired_on > business_today():
        raise RentalError("The date can't be in the future.", "acquired_on")
    clash = for_business(RentalItem, user.business_id).filter(func.lower(RentalItem.name) == name.lower())
    if item is not None:
        clash = clash.filter(RentalItem.id != item.id)
    if clash.first():
        raise RentalError(f"You already have property called {name}.", "name")
    new = item is None
    if new:
        item = RentalItem(business_id=user.business_id)
        db.session.add(item)
    item.kind = kind
    item.name, item.quantity, item.rate, item.rate_unit = name, quantity, rate, rate_unit
    item.cost, item.acquired_on, item.note = cost or 0, acquired_on or business_today(), _clean(note, 200) or None
    item.useful_months = useful_months or item.useful_months or DEFAULT_MONTHS
    db.session.flush()
    tx = None if new else for_business(Transaction, user.business_id).filter_by(source=PURCHASE, source_id=item.id).first()
    if new and paid_now and item.cost > 0:
        tx = Transaction(business_id=user.business_id, kind="property", category=CATEGORY[kind],
                         description=_purchase_words(item), amount=item.cost, occurred_on=item.acquired_on,
                         source=PURCHASE, source_id=item.id, useful_months=item.useful_months, created_by_id=user.id)
        db.session.add(tx)
    elif tx is not None:                    # keep the purchase entry in step with the item
        tx.amount, tx.occurred_on, tx.useful_months = item.cost, item.acquired_on, item.useful_months
        tx.kind, tx.category, tx.description = "property", CATEGORY[kind], _purchase_words(item)
    if tx is not None:
        db.session.flush()
        if item.cost <= 0:
            depreciation.unpost(tx)
            db.session.delete(tx)
        else:
            depreciation.repost(tx)         # its months already over, written again from the new cost and life
    check_breakeven(item)
    return item


def entries(item):
    """The item's rent and expenses (not its purchase), oldest first."""
    return (for_business(Transaction, item.business_id).filter_by(source=RENT, source_id=item.id)
            .order_by(Transaction.occurred_on, Transaction.id).all())


def delete_item(item):
    if entries(item):
        raise RentalError(f"{item.name} has rent or expenses in Finance. Delete those first — or stop renting it out: "
                          "its history stays.")
    for tx in for_business(Transaction, item.business_id).filter_by(source=PURCHASE, source_id=item.id):
        depreciation.unpost(tx)
        db.session.delete(tx)
    db.session.delete(item)


# ---- money --------------------------------------------------------------------------------------

def record_money(user, item, *, kind, amount, occurred_on, category=None, party=None, note=None):
    """Recorded from Finance: rent received for the item (income) or money spent on it (expense)."""
    if kind not in ("income", "expense"):
        raise RentalError("Choose income or expense.", "kind")
    if item.is_equipment:
        raise RentalError(f"{item.name} is business equipment, not rented out.", "item_id")
    if kind == "income" and not item.is_active:
        raise RentalError(f"{item.name} isn't rented out any more. Turn it back on in Stock first.", "item_id")
    if kind == "expense" and category not in EXPENSE_CHOICES:
        raise RentalError("Pick a category from the list.", "category")
    if amount <= 0:
        raise RentalError("Enter the amount.", "amount")
    if occurred_on > business_today():
        raise RentalError("The date can't be in the future.", "occurred_on")
    note = _clean(note, 120)
    if kind == "income":
        category, description = "Rental income", f"Rent: {item.name}" + (f" — {note}" if note else "")
    else:
        description = f"{item.name}: {note or category.lower()}"
    tx = Transaction(business_id=item.business_id, kind=kind, category=category, description=description[:200],
                     amount=amount, party=_clean(party, 120) or None, occurred_on=occurred_on, source=RENT,
                     source_id=item.id, created_by_id=user.id)
    db.session.add(tx)
    db.session.flush()
    check_breakeven(item)
    return tx


def overview(business_id, today=None):
    """Stock page and Finance pop-up: every rental item with its numbers (equipment: equipment_overview)."""
    items = [i for i in for_business(RentalItem, business_id).order_by(RentalItem.is_active.desc(), RentalItem.name)
             if not i.is_equipment]
    by_item = {}
    for t in (for_business(Transaction, business_id).filter(Transaction.source == RENT)
              .order_by(Transaction.occurred_on, Transaction.id)):
        by_item.setdefault(t.source_id, []).append(t)
    return items, {i.id: numbers(i, by_item.get(i.id, []), today) for i in items}


def equipment_overview(business_id, today=None):
    """Stock page: business equipment, each with what it cost, how much of that is used up and its value now."""
    today = today or business_today()
    end = today.replace(day=1)                      # the months that are over, as Finance's depreciation entries
    items = (for_business(RentalItem, business_id).filter(RentalItem.kind == "equipment")
             .order_by(RentalItem.acquired_on.desc(), RentalItem.name).all())
    stats = {}
    for i in items:
        months = i.useful_months or DEFAULT_MONTHS
        used = depreciation.in_period(i.cost, months, i.acquired_on, None, end) if i.cost else 0
        left = max(0, months - ((today.year - i.acquired_on.year) * 12 + today.month - i.acquired_on.month))
        stats[i.id] = {"used": used, "value": i.cost - used, "months": months, "months_left": left,
                       "per_month": i.cost // months if i.cost else 0}
    return items, stats


def item_changed(tx):
    """After Finance changes or deletes a rental entry: the item's break-even may move."""
    if tx.source == RENT and tx.source_id:
        item = db.session.get(RentalItem, tx.source_id)
        if item is not None and item.business_id == tx.business_id:
            db.session.flush()
            check_breakeven(item)


# ---- break-even ---------------------------------------------------------------------------------

def numbers(item, txs=None, today=None):
    """Everything the page shows about one item's money."""
    today = today or business_today()
    txs = entries(item) if txs is None else txs
    income = sum(t.amount for t in txs if t.kind == "income")
    expenses = sum(t.amount for t in txs if t.kind != "income")
    net = income - expenses
    this_month = month_key(today)
    month_income = sum(t.amount for t in txs if t.kind == "income" and month_key(t.occurred_on) == this_month)

    # the first day the running total reached the cost
    reached, running = None, 0
    if item.cost > 0:
        for t in txs:
            running += t.amount if t.kind == "income" else -t.amount
            if running >= item.cost:
                reached = t.occurred_on
                break
    elif txs:
        reached = item.acquired_on                     # it cost nothing: paid for itself from the start

    # months since it was bought (at least 1), and an estimate of the day it pays for itself
    bought = item.acquired_on
    months = max(1, (today.year - bought.year) * 12 + today.month - bought.month - (today.day < bought.day))
    per_month = net / months
    estimate = None
    if item.cost > 0 and net < item.cost and per_month > 0:
        left_months = (item.cost - net) / per_month
        estimate = add_months(this_month, int(left_months + 0.999))
    return {"income": income, "expenses": expenses, "net": net, "cost": item.cost, "month_income": month_income,
            # rounded down, so 99.6% shows 99% — never 100% before it has really paid for itself
            "paid_pct": 0 if net <= 0 else (min(100, net * 100 // item.cost) if item.cost > 0 else 100),
            "paid_back": reached is not None and net >= item.cost, "reached_on": reached, "per_month": round_to_whole_units(per_month),
            "missing": max(0, item.cost - net), "estimate": estimate,
            "estimate_label": month_label(estimate) if estimate else None, "count": sum(1 for t in txs if t.kind == "income")}


def check_breakeven(item):
    """Note the day an item paid for itself, and tell administrators and managers — once."""
    n = numbers(item)
    if n["paid_back"] and n["reached_on"]:
        if item.breakeven_on is None and item.cost > 0:
            people = (User.query.filter(User.business_id == item.business_id, User.is_active_account.is_(True))
                      .filter(User.role.in_([Role.ADMIN, Role.MANAGER])).all())
            from app.models import Business
            cur = db.session.get(Business, item.business_id).currency
            notify(item.business_id, people, kind="rental", key=f"rental-paid:{item.id}",
                   title=f"{item.name} has paid for itself",
                   body=f"Its rent minus its expenses reached what it cost ({fmt(item.cost, cur, True)}). From now on it earns profit.",
                   link=LINKS["rentals"])
        item.breakeven_on = n["reached_on"]
    else:
        item.breakeven_on = None                        # an entry was removed: not paid back any more
