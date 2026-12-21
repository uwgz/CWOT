"""Finance → money with owners (administrators): money in and out, recorded right away for an added owner and once
both sides confirm for one with CountWell Personal (app/utils/owners.py)."""
from datetime import date

from flask import abort, flash, redirect, request, url_for
from flask_login import current_user

from app.models import OwnerLink, OwnerTransfer, Role
from app.routes.business.finance import bp
from app.utils import owners
from app.utils.owners import OwnerError
from app.utils.permissions import require_role
from app.utils.timezones import business_today


def _back():
    return redirect(url_for("finance.index") + "#owners")


def _link():
    link = OwnerLink.query.filter_by(code=request.form.get("owner", ""), business_id=current_user.business_id).first()
    if link is None:
        raise OwnerError("Choose the owner.")
    return link


def _day():
    try:
        return date.fromisoformat(request.form.get("date") or business_today().isoformat())
    except ValueError:
        return None


def _note():
    return " ".join((request.form.get("note") or "").split())


def _transfer(code):
    t = OwnerTransfer.query.filter_by(code=code, business_id=current_user.business_id).first()
    if t is None:
        abort(404)
    return t


def owner_money_context(business):
    """For Finance: each linked owner with what they put in and took out, and the money waiting for a decision."""
    rows = []
    for link in owners.links_of_business(business.id):
        if link.is_active:
            put_in, taken_out = owners.stake(link)
            done = [t for t in link.transfers if t.status == "done"][:8]
            rows.append({"link": link, "waiting": owners.waiting(link), "put_in": put_in, "taken_out": taken_out,
                         "undo_asks": [t for t in done if t.undo_waiting], "recent": done})
    recent = sorted(((t, r["link"]) for r in rows for t in r["recent"]),
                    key=lambda pair: (pair[0].happened_on or date.min), reverse=True)    # every owner's, newest first
    return {"owner_rows": rows, "owner_recent": recent, "out_kinds": owners.OUT_KINDS, "today_iso": business_today().isoformat(),
            "can_undo": owners.can_undo, "undo_days": owners.UNDO_DAYS}


def _started(link):
    return (f"Sent for confirmation: {link.person_name} confirms it in CountWell Personal. Nothing is recorded until then."
            if link.has_personal else "Recorded in Finance.")


@bp.route("/owners/receive", methods=["POST"])
@require_role(Role.ADMIN)
def owner_receive():
    """Money an owner put in, as it arrived in the business."""
    try:
        link = _link()
        owners.receive_in(link, current_user, amount=request.form.get("amount", ""), note=_note(), on=_day())
        flash(_started(link), "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/owners/send", methods=["POST"])
@require_role(Role.ADMIN)
def owner_send():
    """Money the business sends to an owner."""
    try:
        link = _link()
        owners.send_out(link, current_user, amount=request.form.get("amount", ""), kind=request.form.get("kind", ""),
                        note=_note(), on=_day())
        flash(_started(link), "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/owners/money/<code>/confirm", methods=["POST"])
@require_role(Role.ADMIN)
def owner_money_confirm(code):
    """The money an owner sent arrived: how much really arrived, and who carries the difference."""
    t = _transfer(code)
    try:
        on = date.fromisoformat(request.form.get("date") or business_today().isoformat())
    except ValueError:
        on = None
    try:
        if on is None:
            raise OwnerError("Choose the day it arrived.")
        owners.confirm_in(t, current_user, received=request.form.get("received", ""),
                          fee_payer=request.form.get("fee_payer", "person"), on=on)
        flash("Confirmed. It is in Finance as Owner investment, and in the owner's CountWell Personal.", "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/owners/money/<code>/refuse", methods=["POST"])
@require_role(Role.ADMIN)
def owner_money_refuse(code):
    """Money from the owner that never arrived (declined), or money the business takes back (cancelled)."""
    t = _transfer(code)
    try:
        owners.refuse(t, "business", current_user.full_name)
        flash("Done. Nothing was recorded, and the owner is told.", "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/owners/money/<code>/undo", methods=["POST"])
@require_role(Role.ADMIN)
def owner_money_undo(code):
    """Undo a recorded transfer: an added owner's at once, a linked owner's once they agree."""
    t = _transfer(code)
    try:
        if t.person_id is not None:
            owners.ask_undo(t, "business", current_user.full_name, request.form.get("reason", ""))
            flash(f"Asked. Once {t.link.person_name} agrees, it is removed from both sides.", "success")
        else:
            owners.undo_now(t)
            flash("Undone. It is removed from Finance.", "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/owners/money/<code>/undo/<answer>", methods=["POST"])
@require_role(Role.ADMIN)
def owner_money_undo_answer(code, answer):
    """Agree to the owner's undo (both sides removed), keep the transfer, or take the business's request back."""
    if answer not in ("agree", "keep"):
        abort(404)
    t = _transfer(code)
    try:
        owners.answer_undo(t, "business", current_user.full_name, agree=answer == "agree")
        flash("Undone on both sides." if answer == "agree" else "Kept. Nothing was changed.", "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()
