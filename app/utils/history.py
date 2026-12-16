"""The history of an order or purchase (⋮ › History): read from the records themselves (created, steps, payments,
returns), plus record_events for what isn't kept elsewhere (edits, customer changes, removed payments)."""
import json

from flask_login import current_user

from app.extensions import db
from app.models import OrderStep, RecordEvent, StockMovement, StockReturn, StockTransfer, Transaction, User
from app.models.business.sales import STATUS_LABELS
from app.models.mixins import as_utc
from app.utils.i18n import translate
from app.utils.money import fmt
from app.utils.tenant import scoped


def log(kind, record_id, action, *, before=None, after=None, note=None, user=None):
    """Remember one change (saved with the caller's commit)."""
    user = user or current_user
    db.session.add(RecordEvent(business_id=user.business_id, kind=kind, record_id=record_id, action=action,
                               before=(before or "")[:200] or None, after=(after or "")[:200] or None,
                               note=(note or "")[:200] or None, user_id=user.id))


def forget(kind, record_id):
    """The order, purchase or transaction is deleted: its history and its proof files go with it."""
    from app.models import Proof

    scoped(RecordEvent).filter_by(kind=kind, record_id=record_id).delete(synchronize_session=False)
    for p in scoped(Proof).filter_by(kind=kind, record_id=record_id).all():
        db.session.delete(p)


def changes(before, after):
    """[(label, before, after)] for the fields that differ ({label: shown value} each)."""
    return [(label, before[label], after.get(label)) for label in before if before[label] != after.get(label)]


def log_changes(kind, record_id, before, after):
    found = changes(before, after)
    if found:
        log(kind, record_id, "edited", note=json.dumps(found, ensure_ascii=False))


def order_snapshot(sale):
    cur = current_user.business.currency
    return {"Customer": sale.customer_name, "Date": sale.sold_on.isoformat(), "Total": fmt(sale.total, cur, True),
            "Items": sale.items_summary, "Notes": sale.notes or "—"}


def purchase_snapshot(movement):
    cur = current_user.business.currency
    return {"Quantity": f"{movement.quantity:,}", "Cost per item": fmt(movement.unit_cost, cur, True),
            "Date": movement.occurred_on.isoformat(), "Notes": movement.note or "—"}


# ---------------------------------------------------------------- reading it back
def _entry(at, user_id, text, note=None, **args):
    return {"at": as_utc(at), "user_id": user_id, "text": text, "args": args, "note": note, "lines": []}


def _events(kind, record_id):
    found = []
    for e in scoped(RecordEvent).filter_by(kind=kind, record_id=record_id).order_by(RecordEvent.id):
        if e.action == "edited":
            entry = _entry(e.at, e.user_id, {"order": "Order changed", "purchase": "Purchase changed"}.get(kind, "Item changed"))
            try:
                entry["lines"] = [(translate(label), old, new) for label, old, new in json.loads(e.note or "[]")]
            except ValueError:
                pass
        elif e.action == "customer":
            entry = _entry(e.at, e.user_id, "Customer changed from {before} to {after}",
                           before=translate(e.before or ""), after=translate(e.after or ""))
        elif e.action == "payment_removed":
            entry = _entry(e.at, e.user_id, "Payment removed: {amount}", note=e.note, amount=e.after or "")
        else:
            entry = _entry(e.at, e.user_id, e.action, note=e.note)
        found.append(entry)
    return found


def _returns(entries, cur, **where):
    for r in scoped(StockReturn).filter_by(**where).order_by(StockReturn.id):
        text = "Items returned: {n} · {money} back" if r.kind == "sale" else "Sent back to the supplier: {n} · {money} back"
        entries.append(_entry(r.created_at, r.user_id, text, note=r.reason or None, n=f"{r.quantity:,}",
                              money=fmt(r.refund, cur, True), no=r.txn_no or ""))


def _finish(entries):
    """Newest first, each with the person's name and their own date and time."""
    from app.utils.timezones import local_now

    ids = {e["user_id"] for e in entries if e["user_id"]}
    names = dict(db.session.query(User.id, User.full_name).filter(User.id.in_(ids)).all()) if ids else {}
    for e in entries:
        e["who"] = names.get(e["user_id"]) or "—"
        e["local"] = local_now(current_user, e["at"]) if e["at"] else None
    return sorted(entries, key=lambda e: (e["at"] is not None, e["at"]), reverse=True)


def order_history(sale):
    cur = current_user.business.currency
    entries = [_entry(sale.created_at, sale.created_by_id, "Order created")]
    later = scoped(Transaction).filter_by(source="sale_payment", source_id=sale.id).order_by(Transaction.id).all()
    at_order = sale.paid - sum(t.amount for t in later)
    if at_order > 0:
        entries[0]["note"] = translate("Paid at the order: {amount}", amount=fmt(at_order, cur, True))
    before = None
    for step in scoped(OrderStep).filter_by(sale_id=sale.id).order_by(OrderStep.at, OrderStep.id):
        label = translate(STATUS_LABELS.get(step.status, step.status))
        note = translate("Emailed to {email}", email=step.emailed_to) if step.emailed_to else None
        entries.append(_entry(step.at, step.user_id, "Status changed from {before} to {after}" if before else "Status: {after}",
                              note=note, before=before or "", after=label))
        before = label
    for t in later:
        note = t.description.split(" — ", 1)[1] if " — " in (t.description or "") else None
        entries.append(_entry(t.created_at, t.created_by_id, "Payment received: {amount}", note=note,
                              amount=fmt(t.amount, cur, True)))
    _returns(entries, cur, kind="sale", sale_id=sale.id)
    return _finish(entries + _events("order", sale.id))


def purchase_history(movement):
    cur = current_user.business.currency
    entries = [_entry(movement.created_at, movement.user_id,
                      "Opening stock recorded" if movement.kind == "opening" else "Purchase recorded")]
    _returns(entries, cur, kind="purchase", purchase_id=movement.id)
    return _finish(entries + _events("purchase", movement.id))


# what each kind of stock movement is, in the history of one item (SKU)
MOVEMENT_TEXT = {
    "opening": "Opening stock: {n} in", "purchase": "Purchase: {n} in", "sale": "Order: {n} out",
    "sale_return": "Returned by a customer: {n} in", "purchase_return": "Sent back to the supplier: {n} out",
    "used": "Used to make: {n} out", "made": "Made: {n} in", "audit": "Stock count: {n}",
}


def product_history(product):
    """One item (SKU), newest first: what came in (purchases P-INV…, returns, made), what went out (orders S-INV…,
    sent back, used), every move between places (who, from where to where, how many), its name and description."""
    import re

    cur = current_user.business.currency
    entries = []
    for m in scoped(StockMovement).filter_by(product_id=product.id).order_by(StockMovement.id):
        n = abs(m.quantity)
        text = MOVEMENT_TEXT.get(m.kind, "{n}")
        no = m.txn_no or ""
        if m.kind == "sale" and not no:
            found = re.search(r"\b([A-Z]-INV-\d+)\b", m.note or "")
            no = found.group(1) if found else ""
        place = m.location.name if m.location else ""
        bits = []
        if m.kind == "audit":
            n = f"{m.quantity:+,}"
        else:
            n = f"{n:,}"
        if place:
            bits.append(translate("into {place}", place=place) if m.quantity > 0 else translate("from {place}", place=place))
        if m.kind in ("purchase", "opening") and m.unit_cost:
            bits.append(translate("{cost} each", cost=fmt(m.unit_cost, cur, True)))
        entries.append(_entry(m.created_at, m.user_id, text, note=" · ".join(bits) or None, n=n, no=no))
    for t in scoped(StockTransfer).filter_by(product_id=product.id).order_by(StockTransfer.id):
        entries.append(_entry(t.created_at, t.user_id, "Moved {n} from {before} to {after}",
                              n=f"{t.quantity:,}", before=t.from_name, after=t.to_name))
    return _finish(entries + _events("product", product.id))
