"""Accounts → businesses you own part of: link one (password + emailed code; the business approves), send it money,
confirm money it sends, remove the link (app/utils/owners.py)."""
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.models import Business, OwnerLink, OwnerTransfer, PersonalAccount
from app.routes.personal.accounts import bp
from app.utils import confirm_code, owners
from app.utils.confirm_code import ConfirmError
from app.utils.owners import OwnerError
from app.utils.permissions import personal_login_required
from app.utils.money import round_to_cents   # 2 decimals, halves up (round() gives 2.675 → 2.67)
from app.utils.timezones import personal_today

KIND = "plink"


def _back():
    if request.form.get("back") == "transactions":                 # Undo pressed on the Transactions page
        return redirect(url_for("personal.transactions.index"))
    return redirect(url_for("personal.accounts.index") + "#businesses")


def _number(name):
    raw = (request.form.get(name) or "").replace(",", "").replace(" ", "").strip()
    try:
        value = float(raw) if raw else 0.0
    except ValueError:
        raise OwnerError("Enter a number, e.g. 1000 or 12.50.")
    if value != value or value < 0 or value >= 1e12:          # NaN, negative, absurd
        raise OwnerError("Enter a number, e.g. 1000 or 12.50.")
    return round_to_cents(value)


def _account(name):
    raw = request.form.get(name, "")
    return PersonalAccount.query.filter_by(id=int(raw), user_id=current_user.id).first() if raw.isdigit() else None


def _day():
    try:
        return date.fromisoformat(request.form.get("date") or personal_today().isoformat())
    except ValueError:
        raise OwnerError("Choose the day it arrived.")


def _link(code):
    link = OwnerLink.query.filter_by(code=code, person_id=current_user.id).first()
    if link is None:
        abort(404)
    return link


def _transfer(code):
    t = OwnerTransfer.query.filter_by(code=code, person_id=current_user.id).first()
    if t is None:
        abort(404)
    return t


def businesses_context(user):
    """For the Accounts page: the businesses you are linked to (or asked), and what is waiting."""
    rows = [{"link": l, "waiting": owners.waiting(l), "history": owners.history(l, 8, person=user),
             "undo_asks": [t for t in l.transfers if t.undo_waiting]} for l in owners.links_of_person(user)]
    stake_ids = {r["link"].account_id for r in rows if r["link"].is_active}
    from app.utils.currency import RATES
    from app.utils.money import NO_CENTS

    return {"biz_rows": rows, "stake_ids": stake_ids, "out_kinds": owners.OUT_KINDS, "today_iso": personal_today().isoformat(),
            "rates_cad": RATES, "no_cents": sorted(NO_CENTS), "can_undo": owners.can_undo, "undo_days": owners.UNDO_DAYS}


def _intro(business):
    return (f"You are linking your CountWell Personal account to {business.name} as an owner. To continue, enter this "
            "code. The business then approves it on its side.")


@bp.route("/businesses/link", methods=["POST"])
@personal_login_required
def link_business():
    """Step 1: the business's address and your password; a code goes to your email."""
    address = (request.form.get("biz_handle") or request.form.get("business") or "").strip().lower().lstrip("@")
    address = address.rsplit("/", 1)[-1] if "/" in address else address           # a pasted link works too
    try:
        confirm_code.check_password(current_user, request.form.get("secret_check") or request.form.get("password"), KIND)
        business = Business.find(address)
        owners.can_ask(current_user, business)
        shown = confirm_code.send(KIND, current_user, f"biz:{business.id}", subject=f"Link {business.name}",
                                  intro=_intro(business))
    except (ConfirmError, OwnerError) as e:
        flash(str(e))
        return _back()
    flash(shown)
    return redirect(url_for("personal.accounts.link_code"))


def _pending_business():
    row = confirm_code.pending(KIND, current_user.id)
    if row is None or not (row.next_url or "").startswith("biz:"):
        return None
    return Business.query.filter_by(id=int(row.next_url[4:]), is_active=True).first()


@bp.route("/businesses/code", methods=["GET", "POST"])
@personal_login_required
def link_code():
    """Step 2: the code from your email. Then the business is asked to approve."""
    business = _pending_business()
    if business is None:
        flash("This has expired. Start again from Accounts → Link a business.")
        return _back()
    error = None
    if request.method == "POST":
        try:
            payload = confirm_code.check(KIND, current_user.id, request.form.get("code"))
            if payload != f"biz:{business.id}":
                abort(400)
            owners.ask(current_user, business)
            flash(f"Asked. An administrator of {business.name} approves it on their side; you will be told.")
            return _back()
        except (ConfirmError, OwnerError) as e:
            error = str(e)
            if confirm_code.pending(KIND, current_user.id) is None:
                flash(error)
                return _back()
    return render_template("personal/accounts/link_code.html", business=business, error=error,
                           wait=confirm_code.resend_wait(KIND, current_user.id)), (422 if error else 200)


@bp.route("/businesses/code/resend", methods=["POST"])
@personal_login_required
def link_code_resend():
    business = _pending_business()
    if business is None:
        return _back()
    wait = confirm_code.resend_wait(KIND, current_user.id)
    if wait:
        flash(f"Wait {wait} seconds before asking for a new code.")
    else:
        try:
            flash(confirm_code.send(KIND, current_user, f"biz:{business.id}", subject=f"Link {business.name}",
                                    intro=_intro(business)))
        except ConfirmError as e:
            flash(str(e))
    return redirect(url_for("personal.accounts.link_code"))


@bp.route("/businesses/code/cancel", methods=["POST"])
@personal_login_required
def link_code_cancel():
    confirm_code.cancel()
    return _back()


@bp.route("/businesses/<code>/end", methods=["POST"])
@personal_login_required
def end_link(code):
    link = _link(code)
    try:
        owners.end(link, "person")
        flash(f"The link with {link.business.name} is removed. Your account stays with everything in it.")
    except OwnerError as e:
        flash(str(e))
    return _back()


@bp.route("/businesses/<code>/send", methods=["POST"])
@personal_login_required
def send_money(code):
    """Send money to the business from one of your accounts. The business confirms what arrived."""
    link = _link(code)
    try:
        owners.send_in(link, current_user, account=_account("account_id"), amount=_number("amount"),
                           expected=_number("expected"), note=" ".join((request.form.get("note") or "").split()))
        flash(f"Sent for confirmation. {link.business.name} confirms when it arrives; nothing is recorded until then.")
    except OwnerError as e:
        flash(str(e))
    return _back()


@bp.route("/businesses/money/<code>/confirm", methods=["POST"])
@personal_login_required
def confirm_money(code):
    """Money the business sent you arrived (in which account, how much), or money it received came from you (from
which account, how much left it)."""
    t = _transfer(code)
    try:
        if t.direction == "in":
            owners.confirm_in_person(t, current_user, account=_account("account_id"), sent=_number("received"))
        else:
            owners.confirm_out(t, current_user, account=_account("account_id"), received=_number("received"), on=_day())
        flash("Recorded in your accounts, and in the business's Finance.")
    except OwnerError as e:
        flash(str(e))
    return _back()


@bp.route("/businesses/money/<code>/refuse", methods=["POST"])
@personal_login_required
def refuse_money(code):
    """Cancel money you sent that is still waiting, or say no to money the business says it sent or received."""
    t = _transfer(code)
    try:
        owners.refuse(t, "person", current_user.name)
        flash("Done. Nothing was recorded, and the business is told.")
    except OwnerError as e:
        flash(str(e))
    return _back()


@bp.route("/businesses/money/<code>/undo", methods=["POST"])
@personal_login_required
def undo_money(code):
    """Ask the business to undo a recorded transfer (it has to agree)."""
    t = _transfer(code)
    try:
        owners.ask_undo(t, "person", current_user.name, request.form.get("reason", ""))
        flash(f"Asked. Once {t.business.name} agrees, it is removed from both sides.")
    except OwnerError as e:
        flash(str(e))
    return _back()


@bp.route("/businesses/money/<code>/undo/<answer>", methods=["POST"])
@personal_login_required
def answer_undo(code, answer):
    """Agree to the business's undo (both sides removed), keep the transfer, or take your own request back."""
    if answer not in ("agree", "keep"):
        abort(404)
    t = _transfer(code)
    try:
        owners.answer_undo(t, "person", current_user.name, agree=answer == "agree")
        flash("Undone on both sides." if answer == "agree" else "Kept. Nothing was changed.")
    except OwnerError as e:
        flash(str(e))
    return _back()
