"""Business audits: the books at the start, the auditor's entries, the comparison, the report and stock
corrections (app/models/business/business_audit.py)."""
from datetime import date, datetime, timedelta

from app.extensions import db
from app.models import (BusinessAudit, FinanceSettings, Location, Product, RentalItem, Sale, StockMovement)
from app.models.business.business_audit import DEFAULT_CHECKLIST, SECTIONS, new_token
from app.utils import money
from app.utils.i18n import translate
from app.utils.tenant import for_business
from config import BUSINESS_PREFIX
from app.utils.timezones import business_today

MAX_CHECKLIST = 40
MAX_FOUND = 200
MAX_CASH_LINES = 30
MAX_PHOTOS = 120
MAX_NUMBER = 10_000_000
DOC_SALES, DOC_PURCHASES, DOC_DAYS = 10, 5, 30
NOTE_LEN = 300


class AuditError(ValueError):
    pass


# ------------------------------------------------------------------------------------------------ making an audit
def _stock_lines(business_id, location_ids):
    from app.routes.business.stock.locations import sync_business

    sync_business(business_id)                          # locations add up to each product's total first
    lines, n = [], 0
    products = for_business(Product, business_id).filter_by(is_active=True).order_by(Product.name).all()
    for p in products:
        places = sorted((pl for pl in p.places if pl.quantity > 0 and pl.location_id in location_ids),
                        key=lambda pl: (not pl.location.is_bulk, pl.location.name.lower()))
        for pl in places:
            n += 1
            lines.append({"id": f"s{n}", "product_id": p.id, "sku": p.sku, "name": p.name, "unit": p.unit,
                          "location_id": pl.location_id, "location": pl.location.name, "quantity": pl.quantity,
                          "cost": p.average_cost})
    return lines


def _cash_expected(business_id):
    from app.routes.business.finance.capacity import loss_capacity

    if for_business(FinanceSettings, business_id).first() is None:
        return None
    try:
        return int(loss_capacity(business_id)["cash"])
    except Exception:                                  # Finance can't work it out: the auditor still counts
        return None


def _documents(business_id, today):
    since = today - timedelta(days=DOC_DAYS)
    docs, n = [], 0
    for s in (for_business(Sale, business_id).filter(Sale.sold_on >= since)
              .order_by(Sale.sold_on.desc(), Sale.id.desc()).limit(DOC_SALES)):
        n += 1
        docs.append({"id": f"d{n}", "kind": "sale", "no": s.txn_no, "date": s.sold_on.isoformat(),
                     "party": s.customer_name, "amount": s.total})
    for m in (for_business(StockMovement, business_id).filter(StockMovement.kind == "purchase", StockMovement.occurred_on >= since)
              .order_by(StockMovement.occurred_on.desc(), StockMovement.id.desc()).limit(DOC_PURCHASES)):
        n += 1
        docs.append({"id": f"d{n}", "kind": "purchase", "no": m.txn_no or "", "date": m.occurred_on.isoformat(),
                     "party": f"{m.product.name} × {m.quantity:,}" + (f" — {m.note}" if m.note else ""),
                     "amount": m.total_cost})
    return docs


def _assets(business_id):
    items = for_business(RentalItem, business_id).filter_by(is_active=True).order_by(RentalItem.name).all()
    return [{"id": f"a{i}", "item_id": it.id, "name": it.name, "quantity": it.quantity} for i, it in enumerate(items, 1)]


def checklist_lines(text):
    lines = [" ".join(x.split())[:200] for x in (text or "").splitlines()]
    return [x for x in lines if x][:MAX_CHECKLIST]


# An audit job is made in steps (pop-ups on the Audits page): 1 name, instructions and who does it (the job is
# then a draft: only administrators see it), 2 what to check, 3 the stock count (when stock is checked),
# 4 the questions (when "How things are run" is checked). Saving the last step needed takes the books' numbers
# (expected) and opens the job: the auditor is told and can pick it.
STEPS = (("details", "Name and instructions"), ("check", "What to check"), ("stock", "Stock count"),
         ("questions", "Questions"))


def draft_of(audit):
    """What a draft holds until it is made: {"done": [steps], "locations": [ids], "checklist": "one per line"}."""
    return (audit.expected or {}).get("draft") or {}


def steps(audit):
    """The steps of a draft: [{key, n, label, done, needed}] (stock and questions only when checked)."""
    done = set(draft_of(audit).get("done", []))
    needed = {"details": True, "check": True, "stock": audit.has("stock"), "questions": audit.has("checklist")}
    return [{"key": k, "n": n, "label": label, "done": k in done, "needed": needed[k]}
            for n, (k, label) in enumerate(STEPS, 1)]


def next_step(audit):
    """The first step still to do, or None (all done)."""
    return next((s for s in steps(audit) if s["needed"] and not s["done"]), None)


def _details(user, title, note, assigned):
    title = " ".join((title or "").split())[:120]
    if not title:
        raise AuditError("Give the audit a name, e.g. \"Shop audit, November\".")
    if not (note or "").strip():
        raise AuditError("Write instructions for the auditor: where to start, who to ask, what to look at.")
    who = _auditor(user.business_id, assigned)
    return title, (note or "").strip()[:600], who


def start(user, *, title, note, assigned=None):
    """Step 1: a draft job, with everything checked and every place holding stock chosen (changed in steps 2-4)."""
    from app.routes.business.stock.locations import location_summary, sync_business

    title, note, who = _details(user, title, note, assigned)
    sync_business(user.business_id)
    places = [loc.id for loc, n, q in location_summary(user.business_id) if q > 0]
    audit = BusinessAudit(business_id=user.business_id, title=title, note=note, token=_free_token(), status="draft",
                          blind=True, sections=list(SECTIONS), answers={}, created_by_name=user.full_name,
                          assigned_id=who.id if who else None, assigned_name=who.full_name if who else None,
                          expected={"draft": {"done": ["details"], "locations": places,
                                              "checklist": "\n".join(translate(q) for q in DEFAULT_CHECKLIST)}})
    db.session.add(audit)
    return audit


def save_step(audit, user, step, form):
    """Save one step of a draft (form: the pop-up's fields). True when it was the last step: the job is made."""
    if audit.status != "draft":
        raise AuditError("This audit job is already made: its steps can't change any more.")
    d = dict(draft_of(audit))
    bid = audit.business_id
    if step == "details":
        audit.title, audit.note, who = _details(user, form.get("title"), form.get("note"), form.get("assigned"))
        audit.assigned_id, audit.assigned_name = (who.id, who.full_name) if who else (None, None)
    elif step == "check":
        sections = [s for s in SECTIONS if s in form.getlist("sections")]
        if not sections:
            raise AuditError("Choose at least one part to check.")
        audit.sections = sections
    elif step == "stock":
        own = {loc.id for loc in for_business(Location, bid)}
        chosen = sorted({int(x) for x in form.getlist("locations") if x.isdigit() and int(x) in own})
        if not chosen:
            raise AuditError("Choose at least one location to count. If nothing is in stock yet, untick Stock count in step 2.")
        d["locations"], audit.blind = chosen, form.get("blind") == "1"
    elif step == "questions":
        text = form.get("checklist", "")
        if not checklist_lines(text):
            raise AuditError("Write at least one question, one per line.")
        d["checklist"] = text
    else:
        raise AuditError("There is no such step.")
    d["done"] = sorted(set(d.get("done", [])) | {step})
    audit.expected = {"draft": d}                             # (a new dict, so the JSON column is saved)
    if next_step(audit) is None:
        _make(audit)
        return True
    return False


def _make(audit, today=None):
    """All steps done: the books' numbers as they are now, and the job opens."""
    d, bid = draft_of(audit), audit.business_id
    today = today or business_today()
    expected = {}
    if audit.has("stock"):
        own = {loc.id: loc.name for loc in for_business(Location, bid)}
        chosen = {i for i in d.get("locations", []) if i in own}
        if not chosen:
            raise AuditError("The locations chosen in step 3 are gone. Choose them again.")
        expected["stock"] = _stock_lines(bid, chosen)
        expected["locations"] = sorted(own[i] for i in chosen)
    if audit.has("cash"):
        expected["cash"] = _cash_expected(bid)
    if audit.has("documents"):
        expected["documents"] = _documents(bid, today)
    if audit.has("assets"):
        expected["assets"] = _assets(bid)
    if audit.has("checklist"):
        expected["checklist"] = [{"id": f"c{i}", "text": t} for i, t in enumerate(checklist_lines(d.get("checklist", "")), 1)]
    audit.expected, audit.status = expected, "open"


def _free_token():
    while True:
        token = new_token()
        if not BusinessAudit.query.filter_by(token=token).first():
            return token


def auditors(business_id):
    """The business's auditors who can sign in, by name."""
    from app.models import Role, User

    return (for_business(User, business_id).filter(User.role == Role.AUDITOR, User.is_active_account.is_(True))
            .order_by(User.full_name).all())


def _auditor(business_id, value):
    """The auditor chosen in a form ("" or "later": nobody yet, None)."""
    if value in (None, "", "later"):
        return None
    who = next((u for u in auditors(business_id) if str(u.id) == str(value)), None)
    if who is None:
        raise AuditError("Choose an auditor from the list, or Later.")
    return who


def give(audit, value):
    """Give the job to an auditor, to another one, or to nobody yet ("later"). Not once it is picked: then it is
    the auditor's until they send it. Returns the auditor, or None."""
    if audit.is_taken:
        raise AuditError(f"{audit.auditor_name} already picked this job, so it stays theirs until they send it.")
    if audit.status == "draft":
        raise AuditError("Finish the job's steps first: who does it is in step 1.")
    if audit.status == "submitted":
        raise AuditError("This audit was signed and sent, so it is locked.")
    who = _auditor(audit.business_id, value)
    audit.assigned_id, audit.assigned_name = (who.id, who.full_name) if who else (None, None)
    return who


def tell_auditors(audit):
    """A job given to an auditor: a notification (and an email) for them (once per auditor and job)."""
    from app.routes.business.notifications.services import notify

    people = [u for u in auditors(audit.business_id) if u.id == audit.assigned_id]
    if not people:
        return 0
    title = f"New audit job: {audit.title}"
    body = f"“{audit.title}” is for you. Sign in and pick it from Audit jobs."
    return notify(audit.business_id, people, kind="audit", key=f"audit:{audit.id}:for:{audit.assigned_id}",
                  title=title, body=body,
                  link=f"{BUSINESS_PREFIX}/audit-jobs/{audit.token}",
                  email={"subject": title, "tone": "info",
                         "button": ("Open Audit jobs", f"/{audit.business.username}/audit-jobs/")})


def pick(audit, user, now):
    """The auditor takes the job: theirs until they send it. Only one auditor gets it, even if two pick at once.
    Returns True when it is now theirs."""
    if not audit.may_pick(user):
        return False
    n = (BusinessAudit.query.filter(BusinessAudit.id == audit.id, BusinessAudit.auditor_id.is_(None),
                                    BusinessAudit.status == "open")
         .update({BusinessAudit.auditor_id: user.id, BusinessAudit.auditor_name: user.full_name,
                  BusinessAudit.auditor_detail: (user.email or user.username)[:160], BusinessAudit.started_at: now},
                 synchronize_session=False))
    db.session.flush()
    db.session.refresh(audit)
    return n == 1 and audit.auditor_id == user.id


# -------------------------------------------------------------------------------------------- what the auditor enters
def _count(value):
    text = str(value if value is not None else "").replace(",", "").replace(" ", "").strip()
    if text == "":
        return None
    try:
        n = float(text)
    except ValueError:
        raise AuditError("Counts are whole numbers, e.g. 12.")
    if n != n or n < 0 or n > MAX_NUMBER or n != int(n):
        raise AuditError("Counts are whole numbers, e.g. 12.")
    return int(n)


def _text(value, size=NOTE_LEN):
    return " ".join(str(value or "").split())[:size]


def clean_answers(audit, data):
    """What the auditor sent (JSON) -> answers to keep. Unknown lines and wrong values are refused or dropped."""
    if not isinstance(data, dict):
        raise AuditError("Something went wrong. Reload the page; what was saved is kept.")
    exp, out = audit.expected or {}, {}
    cur = audit.business.currency
    if audit.has("stock"):
        ids = {x["id"] for x in exp.get("stock", [])}
        stock = {}
        for k, v in (data.get("stock") or {}).items():
            if k in ids and isinstance(v, dict):
                row = {"count": _count(v.get("count")), "damaged": _count(v.get("damaged")), "note": _text(v.get("note"))}
                if row["count"] is not None or row["damaged"] or row["note"]:
                    stock[k] = row
        out["stock"] = stock
        found = []
        for v in (data.get("found") or [])[:MAX_FOUND]:
            if isinstance(v, dict) and _text(v.get("name")):
                found.append({"name": _text(v.get("name"), 120), "quantity": _count(v.get("quantity")),
                              "note": _text(v.get("note"))})
        out["found"] = found
    if audit.has("cash"):
        lines = []
        for v in (data.get("cash") or [])[:MAX_CASH_LINES]:
            if not isinstance(v, dict) or (not _text(v.get("place")) and str(v.get("amount") or "").strip() == ""):
                continue
            raw = str(v.get("amount") or "").strip()
            try:
                amount = money.parse(raw, cur) if raw else None
            except money.AmountError as e:
                raise AuditError(f"Cash: {e}.")
            if amount is not None and amount < 0:
                raise AuditError("Cash: amounts can't be below zero.")
            lines.append({"place": _text(v.get("place"), 60) or "Cash", "amount": amount})
        out["cash"] = lines
    for section, field, allowed in (("documents", "status", ("seen", "missing", "wrong")),
                                    ("checklist", "answer", ("yes", "no", "na"))):
        if audit.has(section):
            ids = {x["id"] for x in exp.get(section, [])}
            got = {}
            for k, v in (data.get(section) or {}).items():
                if k in ids and isinstance(v, dict):
                    pick = v.get(field) if v.get(field) in allowed else None
                    note = _text(v.get("note"))
                    if pick or note:
                        got[k] = {field: pick, "note": note}
            out[section] = got
    if audit.has("assets"):
        ids = {x["id"] for x in exp.get("assets", [])}
        got = {}
        for k, v in (data.get("assets") or {}).items():
            if k in ids and isinstance(v, dict):
                cond = v.get("condition") if v.get("condition") in ("good", "worn", "broken") else None
                row = {"count": _count(v.get("count")), "condition": cond, "note": _text(v.get("note"))}
                if row["count"] is not None or cond or row["note"]:
                    got[k] = row
        out["assets"] = got
    out["notes"] = str(data.get("notes") or "").strip()[:3000]
    return out


def progress(audit):
    """(done, total) lines answered, for the progress bar."""
    exp, ans = audit.expected or {}, audit.answers or {}
    total = done = 0
    for section, key in (("stock", "count"), ("documents", "status"), ("assets", "count"), ("checklist", "answer")):
        if audit.has(section):
            lines = exp.get(section, [])
            total += len(lines)
            done += sum(1 for x in lines if (ans.get(section) or {}).get(x["id"], {}).get(key) not in (None, ""))
    if audit.has("cash"):
        total += 1
        done += 1 if any(x.get("amount") is not None for x in ans.get("cash") or []) else 0
    return done, total


# ------------------------------------------------------------------------------------------------------ the results
def results(audit):
    exp, ans = audit.expected or {}, audit.answers or {}
    out = {}
    if audit.has("stock"):
        rows, short_value, extra_value, counted, damaged_value = [], 0, 0, 0, 0
        for x in exp.get("stock", []):
            a = (ans.get("stock") or {}).get(x["id"], {})
            count = a.get("count")
            diff = None if count is None else count - x["quantity"]
            value = None if diff is None else diff * x["cost"]
            if diff is not None:
                counted += 1
                if diff < 0:
                    short_value += -value
                elif diff > 0:
                    extra_value += value
            damaged_value += (a.get("damaged") or 0) * x["cost"]
            rows.append(dict(x, count=count, damaged=a.get("damaged") or 0, note=a.get("note") or "", diff=diff,
                             value=value))
        out["stock"] = {"rows": rows, "short_value": short_value, "extra_value": extra_value,
                        "net_value": extra_value - short_value, "counted": counted, "lines": len(rows),
                        "differences": sum(1 for r in rows if r["diff"]), "damaged_value": damaged_value,
                        "found": ans.get("found") or [],
                        "book_value": sum(x["quantity"] * x["cost"] for x in exp.get("stock", []))}
    if audit.has("cash"):
        lines = ans.get("cash") or []
        counted = sum(x["amount"] or 0 for x in lines) if lines else None
        expected = exp.get("cash")
        out["cash"] = {"lines": lines, "counted": counted, "expected": expected,
                       "diff": None if counted is None or expected is None else counted - expected}
    if audit.has("documents"):
        rows = [dict(x, **(ans.get("documents") or {}).get(x["id"], {})) for x in exp.get("documents", [])]
        out["documents"] = {"rows": rows, "seen": sum(1 for r in rows if r.get("status") == "seen"),
                            "missing": sum(1 for r in rows if r.get("status") == "missing"),
                            "wrong": sum(1 for r in rows if r.get("status") == "wrong")}
    if audit.has("assets"):
        rows = []
        for x in exp.get("assets", []):
            a = (ans.get("assets") or {}).get(x["id"], {})
            rows.append(dict(x, count=a.get("count"), condition=a.get("condition"), note=a.get("note") or "",
                             diff=None if a.get("count") is None else a["count"] - x["quantity"]))
        out["assets"] = {"rows": rows}
    if audit.has("checklist"):
        rows = [dict(x, **(ans.get("checklist") or {}).get(x["id"], {})) for x in exp.get("checklist", [])]
        out["checklist"] = {"rows": rows, "no": sum(1 for r in rows if r.get("answer") == "no"),
                            "yes": sum(1 for r in rows if r.get("answer") == "yes")}
    out["notes"] = ans.get("notes") or ""
    return out


# ------------------------------------------------------------------------------- correcting stock, line by line
# each corrected line is an "audit" movement, undone on its own: audit.expected["applied"] = {line id: movement id}

def _audit_moves(audit):
    return for_business(StockMovement, audit.business_id).filter(StockMovement.kind == "audit")


def applied_lines(audit):
    """{line id: movement id} of the lines corrected now. Audits corrected before lines were kept (all at once,
    no ids) are matched to their movements by the note those movements carry."""
    exp = audit.expected or {}
    if "applied" in exp:
        return dict(exp["applied"])
    if not audit.applied_at:
        return {}
    ids = exp.get("applied_moves")
    q = _audit_moves(audit)
    moves = q.filter(StockMovement.id.in_(ids or [0])).all() if ids is not None else \
        q.filter(StockMovement.note.like(f"Audit “{audit.title}”:%")).all()
    out = {}
    for r in results(audit).get("stock", {}).get("rows", []):
        m = next((m for m in moves if m.id not in out.values() and m.product_id == r["product_id"]
                  and m.location_id in (None, r["location_id"])), None)
        if m is not None:
            out[r["id"]] = m.id
    return out


def _save_applied(audit, applied, user):
    exp = dict(audit.expected or {})
    exp.pop("applied_moves", None)
    exp["applied"] = applied
    audit.expected = exp
    if applied:
        audit.applied_at = datetime.now().astimezone()
        audit.applied_by_name = user.full_name
    else:
        audit.applied_at, audit.applied_by_name = None, None


def _row(audit, line_id):
    r = next((r for r in results(audit).get("stock", {}).get("rows", []) if r["id"] == line_id), None)
    if r is None:
        raise AuditError("That line is not in this audit.")
    return r


def _correct(audit, user, r):
    """Move stock by one line's difference. Returns the movement, or None when there is nothing to move."""
    from app.routes.business.stock import locations
    from app.routes.business.stock.costing import recost

    bid = audit.business_id
    if not r["diff"]:
        return None
    product = for_business(Product, bid).filter(Product.id == r["product_id"]).with_for_update().populate_existing().first()
    if product is None:
        raise AuditError(f"{r['name']} is no longer in Stock.")
    locations.sync(product)
    place = for_business(Location, bid).filter(Location.id == r["location_id"]).first() or locations.bulk(bid)
    note = f"Audit “{audit.title}”: counted {r['count']:,} at {r['location']} (books {r['quantity']:,})"[:255]
    day = (audit.submitted_at or datetime.now()).date()
    if r["diff"] > 0:
        n, cost = r["diff"], product.average_cost
        locations.put(product, place, n)
        product.quantity += n
        move = StockMovement(business_id=bid, product_id=product.id, kind="audit", quantity=n, unit_cost=cost,
                             total_cost=n * cost, occurred_on=day, note=note, user_id=user.id, location_id=place.id)
    else:
        n = min(-r["diff"], product.quantity)
        if n <= 0:
            raise AuditError(f"There are no {r['name']} left in Stock to take out.")
        try:
            locations.take(product, n, first=place)
        except locations.LocationError:
            locations.sync(product)
        product.quantity -= n
        move = StockMovement(business_id=bid, product_id=product.id, kind="audit", quantity=-n, unit_cost=0,
                             total_cost=0, occurred_on=day, note=note, user_id=user.id, location_id=place.id)
    db.session.add(move)
    db.session.flush()
    recost(product)
    return move


def _undo(audit, move):
    """Put back what one audit movement did. Stock it added that has been sold since can't be taken back."""
    from app.routes.business.stock import locations
    from app.routes.business.stock.costing import recost

    bid = audit.business_id
    product = for_business(Product, bid).filter(Product.id == move.product_id).with_for_update().populate_existing().first()
    if product is not None:
        if move.quantity > 0 and product.quantity < move.quantity:
            raise AuditError(f"The audit added {move.quantity:,} {product.name}, but only {product.quantity:,} are left "
                             "(the rest were sold since), so the correction can't be undone.")
        locations.sync(product)
        place = for_business(Location, bid).filter(Location.id == move.location_id).first() or locations.bulk(bid)
        if move.quantity < 0:
            locations.put(product, place, -move.quantity)
        elif move.quantity > 0:
            try:
                locations.take(product, move.quantity, first=place)
            except locations.LocationError:
                locations.sync(product)
        product.quantity -= move.quantity
    db.session.delete(move)
    db.session.flush()
    if product is not None:
        recost(product)


def _check_sent(audit):
    if audit.status != "submitted":
        raise AuditError("Stock can be corrected once the auditor has sent the audit.")


def apply_line(audit, user, line_id):
    """Correct one product (one line) to what was counted. Returns the line."""
    _check_sent(audit)
    applied = applied_lines(audit)
    r = _row(audit, line_id)
    if line_id in applied:
        raise AuditError(f"{r['name']} was already corrected with this audit.")
    move = _correct(audit, user, r)
    if move is None:
        raise AuditError(f"{r['name']} has no difference to correct.")
    applied[line_id] = move.id
    _save_applied(audit, applied, user)
    return r


def undo_line(audit, user, line_id):
    """Undo one line's correction. Returns the line."""
    applied = applied_lines(audit)
    r = _row(audit, line_id)
    if line_id not in applied:
        raise AuditError(f"{r['name']} wasn't corrected with this audit.")
    move = _audit_moves(audit).filter(StockMovement.id == applied[line_id]).first()
    if move is not None:
        _undo(audit, move)
    applied.pop(line_id)
    _save_applied(audit, applied, user)
    return r


def apply_counts(audit, user):
    """Correct every line not yet corrected, by the difference found (so sales since the audit stay counted), at
    average cost. Returns how many lines changed."""
    _check_sent(audit)
    applied = applied_lines(audit)
    todo = [r for r in results(audit).get("stock", {}).get("rows", []) if r["diff"] and r["id"] not in applied]
    if not todo:
        raise AuditError("Stock was already corrected with this audit.")
    for r in todo:
        move = _correct(audit, user, r)
        if move is not None:
            applied[r["id"]] = move.id
    _save_applied(audit, applied, user)
    return len(todo)


def undo_counts(audit, user):
    """Undo every corrected line, all or nothing. Returns how many lines changed."""
    applied = applied_lines(audit)
    if not applied:
        raise AuditError("Stock wasn't corrected with this audit.")
    moves = _audit_moves(audit).filter(StockMovement.id.in_(list(applied.values()))).all()
    for m in moves:                       # all checked before anything moves
        p = for_business(Product, audit.business_id).filter(Product.id == m.product_id).first()
        added = sum(x.quantity for x in moves if x.product_id == m.product_id)
        if p is not None and added > 0 and p.quantity < added:
            raise AuditError(f"The audit added {added:,} {p.name}, but only {p.quantity:,} are left (the rest were sold "
                             "since), so the correction can't be undone.")
    for m in sorted(moves, key=lambda m: m.quantity):     # what was taken out goes back first
        _undo(audit, m)
    _save_applied(audit, {}, user)
    return len(applied)


# ------------------------------------------------------------------------------------- the report (PDF and Excel)
def report(audit, user, now=None):
    from app.routes.business.reports.data import Column, Report, Section, row

    res, cur = results(audit), audit.business.currency
    sections = []
    when = audit.submitted_at or audit.saved_at
    overview = [row("Status", {"draft": "Draft", "open": "In progress", "submitted": "Sent by the auditor", "closed": "Closed"}[audit.status]),
                row("Auditor", " · ".join(x for x in (audit.auditor_name, audit.auditor_detail) if x) or "—"),
                row("Sent", when.strftime("%d %b %Y, %H:%M") if audit.submitted_at else "Not yet"),
                row("Prepared by", audit.created_by_name or "—"),
                row("Made", audit.created_at.strftime("%d %b %Y, %H:%M")),
                row("Counting", "Blind (the auditor did not see the expected quantities)" if audit.blind else "Expected quantities shown")]
    if "stock" in res:
        s = res["stock"]
        overview += [row("Stock lines counted", f"{s['counted']} of {s['lines']}"),
                     row("Stock missing (at cost)", money.fmt(s["short_value"], cur)),
                     row("Stock found extra (at cost)", money.fmt(s["extra_value"], cur)),
                     row("Damaged or expired (at cost)", money.fmt(s["damaged_value"], cur))]
    if "cash" in res and res["cash"]["counted"] is not None:
        c = res["cash"]
        overview += [row("Cash counted", money.fmt(c["counted"], cur)),
                     row("Cash expected", money.fmt(c["expected"], cur) if c["expected"] is not None else "Not set in Finance")]
        if c["diff"] is not None:
            overview.append(row("Cash difference", money.fmt(c["diff"], cur)))
    if "documents" in res:
        d = res["documents"]
        overview.append(row("Receipts and invoices", f"{d['seen']} seen · {d['missing']} missing · {d['wrong']} wrong"))
    if audit.applied_at:
        overview.append(row("Stock corrected", f"{audit.applied_at:%d %b %Y} by {audit.applied_by_name}"))
    sections.append(Section("Summary", [Column("What"), Column("Result")], overview, note=audit.note or ""))

    if "stock" in res:
        s = res["stock"]
        rows = [row(x["sku"], x["name"], x["location"], x["quantity"], x["count"] if x["count"] is not None else "—",
                    x["diff"] if x["diff"] is not None else "", x["value"] if x["value"] is not None else None,
                    x["damaged"] or "", x["note"]) for x in s["rows"]]
        rows.append(row("Total", f"{s['lines']} lines", "", sum(x["quantity"] for x in s["rows"]),
                        sum(x["count"] or 0 for x in s["rows"]), "", s["net_value"], "", "", style="total"))
        sections.append(Section("Stock count", [Column("SKU"), Column("Product"), Column("Location"), Column("Books", "int"),
                                                Column("Counted", "int"), Column("Difference", "int"),
                                                Column("Difference at cost", "money"), Column("Damaged", "int"),
                                                Column("Note")], rows,
                                note="Books: what the app said when the audit was made. Difference at cost: the average cost of one item × the difference."))
        if s["found"]:
            sections.append(Section("Found, not on the list", [Column("Product"), Column("Quantity", "int"), Column("Note")],
                                    [row(f["name"], f["quantity"], f["note"]) for f in s["found"]]))
    if "cash" in res:
        c = res["cash"]
        rows = [row(x["place"], x["amount"]) for x in c["lines"]]
        rows.append(row("Counted", c["counted"] or 0, style="total"))
        if c["expected"] is not None:
            rows += [row("Expected (Finance)", c["expected"]), row("Difference", c["diff"] or 0, style="total")]
        sections.append(Section("Cash count", [Column("Where"), Column("Amount", "money")], rows))
    if "documents" in res:
        sections.append(Section("Receipts and invoices", [Column("Date", "date"), Column("No."), Column("Kind"), Column("Who / what"),
                                                          Column("Amount", "money"), Column("Found"), Column("Note")],
                                [row(date.fromisoformat(x["date"]), x["no"], x["kind"].title(), x["party"], x["amount"],
                                     {"seen": "Seen", "missing": "Missing", "wrong": "Wrong"}.get(x.get("status"), "—"),
                                     x.get("note") or "") for x in res["documents"]["rows"]]))
    if "assets" in res:
        sections.append(Section("Items for rent", [Column("Item"), Column("Books", "int"), Column("Counted", "int"),
                                                   Column("Condition"), Column("Note")],
                                [row(x["name"], x["quantity"], x["count"] if x["count"] is not None else "—",
                                     (x["condition"] or "—").title(), x["note"]) for x in res["assets"]["rows"]]))
    if "checklist" in res:
        sections.append(Section("How things are run", [Column("Question"), Column("Answer"), Column("Note")],
                                [row(x["text"], {"yes": "Yes", "no": "No", "na": "Not applicable"}.get(x.get("answer"), "—"),
                                     x.get("note") or "") for x in res["checklist"]["rows"]]))
    if res["notes"]:
        sections.append(Section("Auditor's notes", [Column("Notes")], [row(line) for line in res["notes"].splitlines() if line.strip()]))
    period = f"Audit sent {audit.submitted_at:%d %b %Y}" if audit.submitted_at else f"Audit made {audit.created_at:%d %b %Y}"
    return Report(key="audit", title=audit.title, period=period, start=None, end=None, sections=sections,
                  business=audit.business, user=user, generated_at=now or datetime.now())
