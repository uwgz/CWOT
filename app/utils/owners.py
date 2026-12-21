"""Owners (app/models/owner.py): every change is told to the other side and logged. Linking needs both sides'
password and emailed code; only administrators act for the business. With a linked owner nothing is recorded until
the second side confirms, and both sides' entries are saved in one transaction; with an added owner (no CountWell
Personal) the business's entry is saved right away. Callers commit unless noted."""
import secrets
from datetime import datetime, time, timezone

from app.extensions import db
from app.models import (OwnerLink, OwnerTransfer, PersonalAccount, PersonalTransaction, Role,
                        Transaction)
from app.models.mixins import utcnow
from app.models.personal.finance import FINANCIAL_CATEGORIES, AccountType, TransactionType
from app.utils import money
from app.utils.currency import RATES, convert
from config import BUSINESS_PREFIX
from app.utils.money import round_to_cents   # 2 decimals, halves up (round() gives 2.675 → 2.67)
from app.utils.timezones import local_today

TRANSFER_CATEGORY = FINANCIAL_CATEGORIES["transfer"]["internal_transfer"]
PROFIT_CATEGORY = FINANCIAL_CATEGORIES["income"]["business_revenue"]
FEE_CATEGORY = FINANCIAL_CATEGORIES["expense"]["bank_fees"]
OUT_KINDS = {"capital": "Capital back", "profit": "Share of profit"}
SOURCE = "owner"                          # Transaction.source of the business entries (changed only here)
PAGES = {"settings": "settings/#owners",     # linking an owner: Settings → Owners
         "finance": "finance/#owners"}      # money with an owner: Finance
UNDO_DAYS = 30                            # a recorded transfer can be undone (by both sides) for this long
MAX_OPEN = 10                             # transfers waiting at the same time, per link


class OwnerError(ValueError):
    pass


def _code(model):
    for _ in range(20):
        code = secrets.token_urlsafe(12)[:16]
        if not model.query.filter_by(code=code).first():
            return code
    raise OwnerError("Please try again.")


def supported(currency):
    """CountWell Personal adds accounts up in its own list of currencies."""
    return currency in RATES


def estimate(amount, from_cur, to_cur):
    """An amount in another currency at CountWell's rates (None when one of them isn't known)."""
    if from_cur == to_cur:
        return amount
    if not (supported(from_cur) and supported(to_cur)):
        return None
    return convert(amount, from_cur, to_cur)


def biz_major(minor, currency):
    return float(money.to_major(minor, currency))


def biz_minor(major, currency):
    return money.parse(f"{round(major, money.decimals(currency)):.{money.decimals(currency)}f}", currency)


# ------------------------------------------------------------------ telling the other side

def _tell_business(link, key, title, body, button="Open Settings", page="settings"):
    from app.routes.business.notifications.services import notify, people_with_role

    admins = people_with_role(link.business_id, Role.ADMIN)
    notify(link.business_id, admins, kind="owner", key=key[:80], title=title, body=body,
           link=f"{BUSINESS_PREFIX}/{PAGES[page]}",
           email={"subject": title, "tone": "info", "button": (button, f"/{link.business.username}/{PAGES[page]}")})


def _tell_person(link, key, title, body, level="info"):
    from app.routes.personal.notifications.services import add

    if link.person is None:
        return
    add(link.person, "owner", title, body, level=level, endpoint="personal.accounts.index", key=key[:120], commit=False,
        business_id=link.business_id)


def _log(link, action, detail):
    """The business's activity log, for what the owner did from CountWell Personal (no business user)."""
    from flask import has_request_context, request

    from app.models import AuditLog

    db.session.add(AuditLog(business_id=link.business_id, user_id=None, action=action,
                            details=f"{detail} · by {link.person_name} (owner, from CountWell Personal)",
                            ip_address=request.remote_addr if has_request_context() else None))


def _deliver(link):
    """Email the person's new notifications now (they may not open CountWell Personal for days)."""
    from app.routes.personal.notifications.services import deliver_pending

    if link.person is not None:
        deliver_pending(link.person)


# ------------------------------------------------------------------ linking

def find_link(person, business):
    return (OwnerLink.query.filter(OwnerLink.person_id == person.id, OwnerLink.business_id == business.id,
                                   OwnerLink.status.in_(("asked", "active"))).first())


def can_ask(person, business):
    """Raises OwnerError when this person can't ask this business (yet)."""
    if business is None or not business.is_active:
        raise OwnerError("No business has that address. Check it with the business.")
    if not supported(business.currency):
        raise OwnerError(f"{business.name} works in {business.currency}, which CountWell Personal doesn't count in yet.")
    existing = find_link(person, business)
    if existing is not None:
        raise OwnerError("You are already linked to this business." if existing.is_active
                         else "You already asked this business. It has to approve first.")


def ask(person, business):
    """The person confirmed with their password and code: ask the business. Commits."""
    can_ask(person, business)
    link = OwnerLink(code=_code(OwnerLink), business_id=business.id, person_id=person.id, status="asked",
                     person_name=person.name, person_email=person.email)
    db.session.add(link)
    db.session.flush()
    _tell_business(link, f"owner-ask:{link.id}", f"{person.name} asks to link as an owner",
                   f"{person.name} ({person.email}) wants to link their CountWell Personal account to {business.name} "
                   "as an owner, so money they put in or take out is recorded on both sides. An administrator "
                   "approves it in Settings, with their password and a code sent by email.", button="Review it")
    _tell_person(link, f"owner-asked:{link.id}", f"Waiting for {business.name}",
                 f"An administrator of {business.name} has to approve the link. You will be told here.")
    _log(link, "owner_link_asked", f"{person.name} <{person.email}>")
    db.session.commit()
    _deliver(link)
    return link


def approve(link, admin):
    """An administrator confirmed with their password and code. The owner is the team member chosen in step 1 (an added
    owner becomes this link, with what was recorded); the person gets their stake account. Commits."""
    if link.status != "asked":
        raise OwnerError("This request was already answered.")
    if link.person is None:
        raise OwnerError("This CountWell Personal account no longer exists.")
    if link.employee is None or link.employee not in link_choices(link.business_id):
        raise OwnerError("Choose the team member who asked.")
    added = OwnerLink.query.filter(OwnerLink.business_id == link.business_id, OwnerLink.employee_id == link.employee_id,
                                   OwnerLink.status == "active", OwnerLink.person_id.is_(None)).first()
    link.person_name = link.employee.full_name[:120]
    business = link.business
    if not supported(business.currency):
        raise OwnerError(f"CountWell Personal doesn't count in {business.currency} yet.")
    from app.routes.personal.accounts.services import free_last_four, make_account_number

    account = PersonalAccount(user_id=link.person_id, name=business.name[:120], type=AccountType.INVESTMENT,
                              currency=business.currency, opening=0, last_four=make_account_number(free_last_four(link.person_id)))
    db.session.add(account)
    db.session.flush()
    link.account_id, link.status = account.id, "active"
    link.decided_at, link.decided_by_name = utcnow(), admin.full_name
    if added is not None:                                 # the same owner: their money so far stays theirs
        OwnerTransfer.query.filter_by(link_id=added.id).update({"link_id": link.id})
        link.decided_at = added.decided_at
        db.session.delete(added)
    if business.currency_confirmed_at is None:            # the stake is counted in it from now on
        business.currency_confirmed_at = utcnow()
    _tell_person(link, f"owner-approved:{link.id}", f"{business.name} approved the link",
                 f"Your stake in {business.name} is now an account in Accounts. Send money from Accounts; "
                 f"{business.name} confirms when it arrives.", level="success")
    _tell_business(link, f"owner-approved:{link.id}", f"{link.person_name} is now a linked owner",
                   f"Approved by {admin.full_name}. Money between {link.person_name} and {business.name} is now "
                   "recorded on both sides, once both confirm.")
    from app.utils.audit import audit

    audit("owner_link_approved", f"{link.person_name} <{link.person_email}>")
    db.session.commit()
    _deliver(link)
    return account


def decline(link, admin):
    if link.status != "asked":
        raise OwnerError("This request was already answered.")
    link.status, link.decided_at, link.decided_by_name = "declined", utcnow(), admin.full_name
    _tell_person(link, f"owner-declined:{link.id}", f"{link.business.name} declined the link",
                 "Nothing was shared. Talk to the business if you think it is a mistake.", level="warning")
    from app.utils.audit import audit

    audit("owner_link_declined", f"{link.person_name} <{link.person_email}>")
    db.session.commit()
    _deliver(link)


def _team(business_id, taken):
    from app.models import Employee

    return (Employee.query.filter(Employee.business_id == business_id, Employee.status == "active", Employee.id.notin_(taken))
            .order_by(Employee.first_name, Employee.last_name).all())


def team_choices(business_id):
    """Team members who can be added as owners: still working here and not an owner already."""
    return _team(business_id, db.session.query(OwnerLink.employee_id).filter(
        OwnerLink.business_id == business_id, OwnerLink.status == "active", OwnerLink.employee_id.isnot(None)))


def link_choices(business_id):
    """Team members a CountWell Personal link can be for: not linked yet (an added owner becomes linked)."""
    return _team(business_id, db.session.query(OwnerLink.employee_id).filter(
        OwnerLink.business_id == business_id, OwnerLink.status == "active", OwnerLink.person_id.isnot(None),
        OwnerLink.employee_id.isnot(None)))


def choose_member(link, employee):
    """Step 1 of approving: which team member asked. Every owner is a team member."""
    if link.status != "asked":
        raise OwnerError("This request was already answered.")
    if employee is None or employee not in link_choices(link.business_id):
        raise OwnerError("Choose the team member who asked.")
    link.employee_id = employee.id


def add(business, admin, *, employee, since):
    """A team member as an owner without CountWell Personal: money with them is recorded by the business alone. Commits."""
    if employee is None or employee not in team_choices(business.id):
        raise OwnerError("Choose a team member who isn't an owner yet.")
    if since is None or since > local_today():
        raise OwnerError("Choose the day they became an owner.")
    link = OwnerLink(code=_code(OwnerLink), business_id=business.id, person_id=None, employee_id=employee.id,
                     status="active", person_name=employee.full_name[:120],
                     decided_at=datetime.combine(since, time(12), timezone.utc), decided_by_name=admin.full_name)
    db.session.add(link)
    from app.utils.audit import audit

    audit("owner_added", link.person_name)
    db.session.commit()
    return link


def end(link, by):
    """Either side ends the link. Waiting transfers are cancelled; everything recorded stays. Commits."""
    if link.status not in ("asked", "active"):
        raise OwnerError("This link has already ended.")
    for t in link.transfers:
        if t.is_open:
            t.status, t.decided_at, t.decided_by_name = "cancelled", utcnow(), "link ended"
    link.status, link.ended_at, link.ended_by = "ended", utcnow(), by
    name = link.business.name
    if by == "person":
        _tell_business(link, f"owner-ended:{link.id}", f"{link.person_name} removed the link",
                       f"Money between {link.person_name} and {name} is no longer recorded on both sides. "
                       "What was recorded stays.")
        _log(link, "owner_link_ended", link.person_name)
    else:
        _tell_person(link, f"owner-ended:{link.id}", f"{name} removed the link",
                     f"Your account “{link.account.name if link.account else name}” stays, with everything in it; "
                     "it is no longer linked.", level="warning")
        from app.utils.audit import audit

        audit("owner_link_ended", link.person_name)
    db.session.commit()
    _deliver(link)


def links_of_person(person):
    return (OwnerLink.query.filter(OwnerLink.person_id == person.id, OwnerLink.status.in_(("asked", "active")))
            .order_by(OwnerLink.id).all())


def links_of_business(business_id):
    return (OwnerLink.query.filter(OwnerLink.business_id == business_id, OwnerLink.status.in_(("asked", "active")))
            .order_by(OwnerLink.status, OwnerLink.id).all())


def stake(link):
    """In and out so far on the business side (smallest unit of its currency): (put in, taken out)."""
    rows = (Transaction.query.with_entities(Transaction.kind, db.func.coalesce(db.func.sum(Transaction.amount), 0))
            .filter(Transaction.business_id == link.business_id, Transaction.source == SOURCE,
                    Transaction.source_id.in_(db.session.query(OwnerTransfer.id).filter(OwnerTransfer.link_id == link.id)),
                    Transaction.category.in_(("Owner investment", "Owner withdrawal")))
            .group_by(Transaction.kind).all())
    totals = dict(rows)
    return int(totals.get("fin_in", 0)), int(totals.get("fin_out", 0))


# ------------------------------------------------------------------ money: the person sends (in)

def _open_count(link):
    return OwnerTransfer.query.filter(OwnerTransfer.link_id == link.id,
                                      OwnerTransfer.status.in_(("waiting_business", "waiting_person"))).count()


def send_in(link, person, *, account, amount, expected, note=""):
    """The person sends `amount` (in their account's currency) from `account`; the business should receive
    `expected` (major units of its currency). Nothing is recorded until the business confirms. Commits."""
    if not link.is_active or link.person_id != person.id:
        raise OwnerError("This business isn't linked.")
    if account is None or account.user_id != person.id or account.id == link.account_id:
        raise OwnerError("Choose the account the money leaves from.")
    if not amount or amount <= 0:
        raise OwnerError("Enter how much you send.")
    cur = link.business.currency
    if account.currency == cur:
        expected = amount
    if not expected or expected <= 0:
        raise OwnerError(f"Enter how much {link.business.name} should receive, in {cur}.")
    if _open_count(link) >= MAX_OPEN:
        raise OwnerError("Too many transfers are waiting. Wait until some are confirmed.")
    try:
        business_amount = biz_minor(expected, cur)
    except money.AmountError as e:
        raise OwnerError(str(e)) from e
    t = OwnerTransfer(code=_code(OwnerTransfer), link_id=link.id, business_id=link.business_id, person_id=person.id,
                      direction="in", kind="investment", status="waiting_business", note=(note or "")[:200] or None,
                      business_currency=cur, business_amount=business_amount, person_account_id=account.id,
                      person_currency=account.currency, person_amount=round_to_cents(amount), created_by_name=person.name)
    db.session.add(t)
    db.session.flush()
    sent = f"{amount:,.2f} {account.currency}".replace(".00 ", " ")
    exp = money.fmt(business_amount, cur, code=True)
    _tell_business(link, f"owner-in:{t.id}", f"{person.name} is sending {exp}",
                   f"{person.name} is sending {exp}" + (f" ({sent})" if account.currency != cur else "")
                   + f" as owner investment{': ' + t.note if t.note else ''}. When it arrives, confirm it in Finance "
                   "with the amount that really arrived. Nothing is recorded until then.", button="Confirm it", page="finance")
    _log(link, "owner_money_sent", f"{exp} from {person.name}")
    db.session.commit()
    return t


def confirm_in(t, admin, *, received, fee_payer="person", on=None):
    """The business confirms what arrived (major units of its currency). Both sides are recorded now. Commits."""
    if t.status != "waiting_business" or t.direction != "in":
        raise OwnerError("This transfer was already answered.")
    link, cur = t.link, t.business_currency
    if not link.is_active or link.account is None:
        raise OwnerError("This owner is no longer linked.")
    try:
        got = money.parse(received, cur) if isinstance(received, str) else biz_minor(received, cur)
    except money.AmountError as e:
        raise OwnerError(str(e)) from e
    if got <= 0:
        raise OwnerError("Enter the amount that arrived.")
    on = on or local_today()
    if on > local_today():
        raise OwnerError("The money can't arrive in the future.")
    fee_payer = fee_payer if fee_payer in ("person", "business") else "person"
    short = max(t.business_amount - got, 0)              # less arrived than was sent: a bank fee or the rate
    if not short:
        fee_payer = None

    # the business: owner investment (+ the fee, when the business carries it)
    invested = t.business_amount if fee_payer == "business" else got
    tx = Transaction(business_id=t.business_id, kind="fin_in", category="Owner investment",
                     description=f"Owner investment from {link.person_name}", amount=invested, party=link.person_name,
                     occurred_on=on, source=SOURCE, source_id=t.id, created_by_id=admin.id)
    db.session.add(tx)
    fee_tx = None
    if fee_payer == "business":
        fee_tx = Transaction(business_id=t.business_id, kind="expense", category="Taxes & fees",
                             description=f"Bank fee on {link.person_name}'s investment", amount=short, party=None,
                             occurred_on=on, source=SOURCE, source_id=t.id, created_by_id=admin.id)
        db.session.add(fee_tx)

    # the person: their account → their stake (+ the fee as an expense, when they carry it)
    stake_amount = biz_major(invested, cur)
    fee_personal = 0.0
    if fee_payer == "person":
        fee_personal = round_to_cents(t.person_amount * short / t.business_amount)
    note = f"Owner investment in {t.business.name}"
    out = PersonalTransaction(user_id=t.person_id, account_id=t.person_account_id, date=on,
                              amount=-round_to_cents(t.person_amount - fee_personal), type=TransactionType.TRANSFER,
                              category=TRANSFER_CATEGORY, note=note)
    db.session.add(out)
    db.session.flush()
    out.transfer_id = out.id
    db.session.add(PersonalTransaction(user_id=t.person_id, account_id=link.account_id, date=on, amount=stake_amount,
                                       type=TransactionType.TRANSFER, category=TRANSFER_CATEGORY, note=note,
                                       transfer_id=out.id))
    if fee_personal > 0:
        fee = PersonalTransaction(user_id=t.person_id, account_id=t.person_account_id, date=on, amount=-fee_personal,
                                  type=TransactionType.EXPENSE, category=FEE_CATEGORY,
                                  note=f"Bank fee: sending to {t.business.name}")
        db.session.add(fee)
        db.session.flush()
        t.person_fee_tx_id = fee.id
    db.session.flush()
    t.status, t.business_received, t.fee_payer, t.happened_on = "done", got, fee_payer, on
    t.decided_at, t.decided_by_name = utcnow(), admin.full_name
    t.business_tx_id, t.business_fee_tx_id, t.person_transfer_id = tx.id, fee_tx.id if fee_tx else None, out.id
    arrived = money.fmt(got, cur, code=True)
    body = f"{t.business.name} confirmed {arrived} arrived. Your stake went up by {money.fmt(invested, cur, code=True)}."
    if fee_payer == "person":
        body += f" {money.fmt(short, cur, code=True)} less arrived than sent: recorded as a bank fee."
    elif fee_payer == "business":
        body += f" The business carries the {money.fmt(short, cur, code=True)} bank fee."
    _tell_person(link, f"owner-in-done:{t.id}", f"{t.business.name} received your money", body, level="success")
    from app.utils.audit import audit

    audit("owner_money_received", f"{arrived} from {link.person_name}")
    db.session.commit()
    _deliver(link)
    return t


# ------------------------------------------------------------------ money: the business starts it

def _minor(amount, cur, empty):
    try:
        minor = money.parse(amount, cur) if isinstance(amount, str) else biz_minor(amount, cur)
    except money.AmountError as e:
        raise OwnerError(str(e)) from e
    if minor <= 0:
        raise OwnerError(empty)
    return minor


def _business_entry(t, on, by_id):
    """Finance's Owner investment / Owner withdrawal for a transfer."""
    name = t.link.person_name
    if t.direction == "in":
        tx = Transaction(business_id=t.business_id, kind="fin_in", category="Owner investment",
                         description=f"Owner investment from {name}", amount=t.business_received or t.business_amount)
    else:
        tx = Transaction(business_id=t.business_id, kind="fin_out", category="Owner withdrawal",
                         description=f"{OUT_KINDS[t.kind]} to {name}", amount=t.business_amount)
    tx.party, tx.occurred_on, tx.source, tx.source_id, tx.created_by_id = name, on, SOURCE, t.id, by_id
    db.session.add(tx)
    db.session.flush()
    t.business_tx_id = tx.id
    return tx


def _start(link, admin, *, direction, kind, amount, note, on):
    """A transfer the business starts: recorded now for an added owner, else waiting for the owner."""
    if not link.is_active:
        raise OwnerError("This person is no longer an owner.")
    if on is None or on > local_today():
        raise OwnerError("Choose the day of the transfer; it can't be in the future.")
    cur = link.business.currency
    minor = _minor(amount, cur, "Enter the amount.")
    if link.has_personal and _open_count(link) >= MAX_OPEN:
        raise OwnerError("Too many transfers are waiting. Wait until some are confirmed.")
    t = OwnerTransfer(code=_code(OwnerTransfer), link_id=link.id, business_id=link.business_id, person_id=link.person_id,
                      direction=direction, kind=kind, note=(note or "")[:200] or None, business_currency=cur,
                      business_amount=minor, created_by_name=admin.full_name,
                      status="waiting_person" if link.has_personal else "done")
    db.session.add(t)
    db.session.flush()
    if not link.has_personal:
        t.happened_on, t.decided_at, t.decided_by_name = on, utcnow(), admin.full_name
        if direction == "in":
            t.business_received = minor
        _business_entry(t, on, admin.id)
    elif direction == "in":
        t.happened_on = on
    return t


def receive_in(link, admin, *, amount, note="", on=None):
    """Money an owner put into the business, as the business saw it arrive (major units of its currency). A linked
    owner confirms which of their accounts it came from before anything is recorded. Commits."""
    t = _start(link, admin, direction="in", kind="investment", amount=amount, note=" ".join((note or "").split()),
               on=on or local_today())
    what = money.fmt(t.business_amount, t.business_currency, code=True)
    if link.has_personal:
        _tell_person(link, f"owner-in-asked:{t.id}", f"{link.business.name} received {what} from you",
                     f"Owner investment{': ' + t.note if t.note else ''}. Confirm it in Accounts and choose the account "
                     "it came from. Nothing is recorded until then.")
    from app.utils.audit import audit

    audit("owner_money_received", f"{what} from {link.person_name}")
    db.session.commit()
    _deliver(link)
    return t


def send_out(link, admin, *, amount, kind, note="", on=None):
    """The business sends `amount` (major units of its currency) to the owner. A linked owner confirms it arrived
    before anything is recorded. Commits."""
    if kind not in OUT_KINDS:
        raise OwnerError("Choose capital back or share of profit.")
    note = " ".join((note or "").split())
    if not note:
        raise OwnerError("Write a note saying what the money is for.")
    t = _start(link, admin, direction="out", kind=kind, amount=amount, note=note, on=on or local_today())
    what = money.fmt(t.business_amount, t.business_currency, code=True)
    if link.has_personal:
        _tell_person(link, f"owner-out:{t.id}", f"{link.business.name} is sending you {what}",
                     f"{OUT_KINDS[kind]}{': ' + t.note if t.note else ''}. When it arrives, confirm it in Accounts and "
                     "choose the account it went into. Nothing is recorded until then.")
    from app.utils.audit import audit

    audit("owner_money_sent_out", f"{what} to {link.person_name} ({OUT_KINDS[kind].lower()})")
    db.session.commit()
    _deliver(link)
    return t


def confirm_out(t, person, *, account, received, on=None):
    """The person confirms the money arrived in `account` (`received` in its currency). Both sides recorded. Commits."""
    if t.status != "waiting_person" or t.direction != "out" or t.person_id != person.id:
        raise OwnerError("This transfer was already answered.")
    link, cur = t.link, t.business_currency
    if not link.is_active or link.account is None:
        raise OwnerError("This business is no longer linked.")
    if account is None or account.user_id != person.id or account.id == link.account_id:
        raise OwnerError("Choose the account the money arrived in.")
    sent = biz_major(t.business_amount, cur)
    if account.currency == cur:
        received = received or sent
    if not received or received <= 0:
        raise OwnerError("Enter how much arrived.")
    received = round_to_cents(received)
    on = on or local_today()
    if on > local_today():
        raise OwnerError("The money can't arrive in the future.")

    tx = _business_entry(t, on, None)

    expected = estimate(sent, cur, account.currency)
    fee = round_to_cents(expected - received) if expected is not None and expected - received >= 0.01 else 0.0
    gross = round_to_cents(received + fee)                     # what the business's money was worth in that account
    note = f"{OUT_KINDS[t.kind]} from {t.business.name}"
    if t.kind == "capital":
        out = PersonalTransaction(user_id=person.id, account_id=link.account_id, date=on, amount=-sent,
                                  type=TransactionType.TRANSFER, category=TRANSFER_CATEGORY, note=note)
        db.session.add(out)
        db.session.flush()
        out.transfer_id = out.id
        db.session.add(PersonalTransaction(user_id=person.id, account_id=account.id, date=on, amount=gross,
                                           type=TransactionType.TRANSFER, category=TRANSFER_CATEGORY, note=note,
                                           transfer_id=out.id))
        first = out.id
    else:
        income = PersonalTransaction(user_id=person.id, account_id=account.id, date=on, amount=gross,
                                     type=TransactionType.INCOME, category=PROFIT_CATEGORY, note=note)
        db.session.add(income)
        db.session.flush()
        first = income.id
    if fee:
        f = PersonalTransaction(user_id=person.id, account_id=account.id, date=on, amount=-fee,
                                type=TransactionType.EXPENSE, category=FEE_CATEGORY,
                                note=f"Bank fee: money from {t.business.name}")
        db.session.add(f)
        db.session.flush()
        t.person_fee_tx_id = f.id
    db.session.flush()
    t.status, t.happened_on, t.decided_at, t.decided_by_name = "done", on, utcnow(), person.name
    t.person_account_id, t.person_currency, t.person_amount = account.id, account.currency, received
    t.business_tx_id, t.person_transfer_id = tx.id, first
    what = money.fmt(t.business_amount, cur, code=True)
    _tell_business(link, f"owner-out-done:{t.id}", f"{link.person_name} received {what}",
                   f"{link.person_name} confirmed the money arrived. Recorded in Finance as Owner withdrawal "
                   f"({OUT_KINDS[t.kind].lower()}).", button="Open Finance", page="finance")
    _log(link, "owner_money_confirmed", f"{what} to {link.person_name}")
    db.session.commit()
    return t


def confirm_in_person(t, person, *, account, sent):
    """The owner confirms the money the business received left `account` (`sent` in its currency): both sides are
    recorded, on the day the business gave. More sent than arrived is the owner's bank fee. Commits."""
    if t.status != "waiting_person" or t.direction != "in" or t.person_id != person.id:
        raise OwnerError("This transfer was already answered.")
    link, cur = t.link, t.business_currency
    if not link.is_active or link.account is None:
        raise OwnerError("This business is no longer linked.")
    if account is None or account.user_id != person.id or account.id == link.account_id:
        raise OwnerError("Choose the account the money came from.")
    arrived = biz_major(t.business_amount, cur)
    if account.currency == cur:
        sent = sent or arrived
    if not sent or sent <= 0:
        raise OwnerError("Enter how much left your account.")
    sent, on = round_to_cents(sent), t.happened_on or local_today()

    t.business_received = t.business_amount
    tx = _business_entry(t, on, None)
    expected = estimate(arrived, cur, account.currency)
    fee = round_to_cents(sent - expected) if expected is not None and sent - expected >= 0.01 else 0.0
    note = f"Owner investment in {t.business.name}"
    out = PersonalTransaction(user_id=person.id, account_id=account.id, date=on, amount=-round_to_cents(sent - fee),
                              type=TransactionType.TRANSFER, category=TRANSFER_CATEGORY, note=note)
    db.session.add(out)
    db.session.flush()
    out.transfer_id = out.id
    db.session.add(PersonalTransaction(user_id=person.id, account_id=link.account_id, date=on, amount=arrived,
                                       type=TransactionType.TRANSFER, category=TRANSFER_CATEGORY, note=note,
                                       transfer_id=out.id))
    if fee:
        f = PersonalTransaction(user_id=person.id, account_id=account.id, date=on, amount=-fee,
                                type=TransactionType.EXPENSE, category=FEE_CATEGORY,
                                note=f"Bank fee: sending to {t.business.name}")
        db.session.add(f)
        db.session.flush()
        t.person_fee_tx_id, t.fee_payer = f.id, "person"
    t.status, t.decided_at, t.decided_by_name = "done", utcnow(), person.name
    t.person_account_id, t.person_currency, t.person_amount = account.id, account.currency, sent
    t.business_tx_id, t.person_transfer_id = tx.id, out.id
    what = money.fmt(t.business_amount, cur, code=True)
    _tell_business(link, f"owner-in-done:{t.id}", f"{link.person_name} confirmed {what}",
                   f"{link.person_name} confirmed the money came from them. Recorded in Finance as Owner investment.",
                   button="Open Finance", page="finance")
    _log(link, "owner_money_confirmed", f"{what} from {link.person_name}")
    db.session.commit()
    return t


# ------------------------------------------------------------------ saying no

def refuse(t, by, who):
    """The side asked to confirm says no (declined), or the side that started it takes it back (cancelled). Commits."""
    if not t.is_open:
        raise OwnerError("This transfer was already answered.")
    link = t.link
    answering = "business" if t.status == "waiting_business" else "person"
    t.status = "declined" if by == answering else "cancelled"
    t.decided_at, t.decided_by_name = utcnow(), who
    amount = money.fmt(t.business_amount, t.business_currency, code=True)
    if by == "person":
        _tell_business(link, f"owner-x:{t.id}", f"{link.person_name} {'cancelled' if t.status == 'cancelled' else 'declined'} {amount}",
                       "Nothing was recorded." if t.status == "cancelled"
                       else f"{link.person_name} says "
                       + ("it didn't come from them" if t.direction == "in" else "the money didn't arrive")
                       + ". Nothing was recorded.",
                       button="Open Finance", page="finance")
        _log(link, f"owner_money_{t.status}", amount)
    else:
        _tell_person(link, f"owner-x:{t.id}", f"{link.business.name} {'cancelled' if t.status == 'cancelled' else 'declined'} {amount}",
                     "Nothing was recorded." if t.status == "cancelled"
                     else f"{link.business.name} says the money didn't arrive. Nothing was recorded.", level="warning")
        from app.utils.audit import audit

        audit(f"owner_money_{t.status}", f"{amount} · {link.person_name}")
    db.session.commit()
    _deliver(link)


def waiting(link):
    return [t for t in link.transfers if t.is_open]


def history(link, limit=10, person=None):
    """Finished transfers; for the person, only theirs (not what the business recorded alone before they linked)."""
    return [t for t in link.transfers if not t.is_open and (person is None or t.person_id == person.id)][:limit]


# ------------------------------------------------------------------ undo (both sides agree)

def can_undo(t, today=None):
    """A recorded transfer from the last UNDO_DAYS days, with no undo already asked."""
    from datetime import timedelta

    today = today or local_today()
    return (t.status == "done" and t.undo_asked_by is None and t.happened_on is not None
            and t.happened_on >= today - timedelta(days=UNDO_DAYS) and t.link is not None and t.link.is_active)


def _what(t):
    amount = money.fmt(t.business_received if t.direction == "in" and t.business_received else t.business_amount,
                       t.business_currency, code=True)
    kind = "owner investment" if t.direction == "in" else OUT_KINDS[t.kind].lower()
    return f"the {amount} {kind} of {t.happened_on.strftime('%b')} {t.happened_on.day}"


def undo_now(t):
    """A transfer the business recorded alone (an added owner's): the business removes it alone. Commits."""
    if t.person_id is not None or not can_undo(t):
        raise OwnerError(f"Only transfers recorded in the last {UNDO_DAYS} days can be undone.")
    what = _what(t)
    for tx_id in (t.business_tx_id, t.business_fee_tx_id):
        row = db.session.get(Transaction, tx_id) if tx_id else None
        if row is not None and row.business_id == t.business_id and row.source == SOURCE:
            db.session.delete(row)
    t.status, t.business_tx_id, t.business_fee_tx_id = "undone", None, None
    from app.utils.audit import audit

    audit("owner_undo_agreed", f"{what} · {t.link.person_name}")
    db.session.commit()


def ask_undo(t, by, who, reason=""):
    """One side asks to undo a recorded transfer; the other side has to agree. Commits."""
    if not can_undo(t):
        raise OwnerError(f"Only transfers recorded in the last {UNDO_DAYS} days can be undone, once.")
    reason = " ".join((reason or "").split())[:200]
    t.undo_asked_by, t.undo_asked_by_name, t.undo_reason, t.undo_asked_at = by, who, reason or None, utcnow()
    link, what = t.link, _what(t)
    why = f" Reason: {reason}." if reason else ""
    if by == "person":
        _tell_business(link, f"owner-undo:{t.id}", f"{link.person_name} asks to undo {what}",
                       f"If you agree, it is removed from Finance and from their CountWell Personal.{why} Answer on the "
                       "Finance page.", button="Open Finance", page="finance")
        _log(link, "owner_undo_asked", what)
    else:
        _tell_person(link, f"owner-undo:{t.id}", f"{link.business.name} asks to undo {what}",
                     f"If you agree, it is removed from your accounts and from the business's Finance.{why} "
                     "Answer in Accounts.", level="warning")
        from app.utils.audit import audit

        audit("owner_undo_asked", f"{what} · {link.person_name}")
    db.session.commit()
    _deliver(link)


def answer_undo(t, by, who, agree):
    """The other side agrees (everything the transfer recorded is removed on both sides) or keeps it. The side that
    asked can also take its request back (agree=False). Commits."""
    if not t.undo_waiting:
        raise OwnerError("There is no undo waiting for this transfer.")
    if agree and by == t.undo_asked_by:
        raise OwnerError("The other side has to agree.")
    link, what, asked_by = t.link, _what(t), t.undo_asked_by
    if agree:
        for tx_id in (t.business_tx_id, t.business_fee_tx_id):
            row = db.session.get(Transaction, tx_id) if tx_id else None
            if row is not None and row.business_id == t.business_id and row.source == SOURCE:
                db.session.delete(row)
        ids = [i for i in (t.person_transfer_id, t.person_fee_tx_id) if i]
        if ids:
            (PersonalTransaction.query
             .filter(PersonalTransaction.user_id == t.person_id,
                     db.or_(PersonalTransaction.id.in_(ids), PersonalTransaction.transfer_id == t.person_transfer_id))
             .delete(synchronize_session=False))
        t.status = "undone"
        t.business_tx_id = t.business_fee_tx_id = None
    t.undo_asked_by = t.undo_asked_by_name = t.undo_asked_at = None
    if not agree:
        t.undo_reason = None
    verb = "undone" if agree else ("kept" if by != asked_by else "kept: the request was taken back")
    title = f"{what[0].upper() + what[1:]} was {verb}"
    body = ("It is removed from both sides: the business's Finance and the owner's CountWell Personal." if agree
            else "Nothing was changed.")
    _tell_person(link, f"owner-undo-done:{t.id}:{int(agree)}", title, body, level="success" if agree else "info")
    _tell_business(link, f"owner-undo-done:{t.id}:{int(agree)}", title, body, button="Open Finance", page="finance")
    if by == "person":
        _log(link, "owner_undo_" + ("agreed" if agree else "refused"), what)
    else:
        from app.utils.audit import audit

        audit("owner_undo_" + ("agreed" if agree else "refused"), f"{what} · {link.person_name}")
    db.session.commit()
    _deliver(link)
