"""Settings → Owners (administrators): add an owner without CountWell Personal, approve (password + emailed code) or
decline a link, remove an owner. Money with owners is on the Finance page."""
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Employee, OwnerLink, Role
from app.routes.business.settings import bp
from app.utils import confirm_code, owners
from app.utils.confirm_code import ConfirmError
from app.utils.owners import OwnerError
from app.utils.permissions import require_role
from app.utils.timezones import business_today

KIND = "blink"


def _back():
    return redirect(url_for("settings.index") + "#owners")


def _link(code):
    link = OwnerLink.query.filter_by(code=code, business_id=current_user.business_id).first()
    if link is None:
        abort(404)
    return link


def owners_context(business):
    """For the Owners card in Settings: who asked to link, and the owners."""
    return {"owner_links": owners.links_of_business(business.id), "owner_team": owners.team_choices(business.id),
            "owner_link_team": owners.link_choices(business.id), "today_iso": business_today().isoformat()}


def _employee():
    raw = request.form.get("employee", "")
    return Employee.query.filter_by(id=int(raw), business_id=current_user.business_id).first() if raw.isdigit() else None


@bp.route("/owners/add", methods=["POST"])
@require_role(Role.ADMIN)
def owner_add():
    """A team member as an owner, without CountWell Personal."""
    try:
        try:
            since = date.fromisoformat(request.form.get("since") or "")
        except ValueError:
            since = None
        link = owners.add(current_user.business, current_user, employee=_employee(), since=since)
        flash(f"{link.person_name} is an owner. Money with them is recorded in Finance.", "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/owners/<code>/approve", methods=["POST"])
@require_role(Role.ADMIN)
def owner_approve(code):
    """Step 1: which team member asked, the administrator's password, then a code to their email."""
    link = _link(code)
    try:
        owners.choose_member(link, _employee())
        db.session.commit()
    except OwnerError as e:
        flash(str(e), "error")
        return _back()
    try:
        confirm_code.check_password(current_user, request.form.get("secret_check") or request.form.get("password"), KIND)
        shown = confirm_code.send(KIND, current_user, f"link:{link.id}", business=current_user.business,
                                  subject=f"Approve {link.person_name} as an owner",
                                  intro=f"You are approving {link.person_name} ({link.person_email}) as a linked owner "
                                        f"of {current_user.business.name}. To finish, enter this code:")
    except ConfirmError as e:
        flash(str(e), "error")
        return _back()
    flash(shown, "info")
    return redirect(url_for("settings.owner_code"))


def _pending_link():
    row = confirm_code.pending(KIND, current_user.id)
    if row is None or not (row.next_url or "").startswith("link:"):
        return None
    link = OwnerLink.query.filter_by(id=int(row.next_url[5:]), business_id=current_user.business_id).first()
    return link if link is not None and link.status == "asked" else None


@bp.route("/owners/code", methods=["GET", "POST"])
@require_role(Role.ADMIN)
def owner_code():
    """Step 2: the code from the email. Then the link is active and the person gets their stake account."""
    link = _pending_link()
    if link is None:
        flash("This approval has expired. Start again from Settings.", "error")
        return _back()
    error = None
    if request.method == "POST":
        try:
            payload = confirm_code.check(KIND, current_user.id, request.form.get("code"))
            if payload != f"link:{link.id}":
                abort(400)
            owners.approve(link, current_user)
            flash(f"{link.person_name} is now a linked owner. Money between you is recorded on both sides once "
                  "both confirm.", "success")
            return _back()
        except (ConfirmError, OwnerError) as e:
            error = str(e)
            if confirm_code.pending(KIND, current_user.id) is None:
                flash(error, "error")
                return _back()
    return render_template("business/settings/owner_code.html", page_title="Approve an owner", link=link, error=error,
                           wait=confirm_code.resend_wait(KIND, current_user.id)), (422 if error else 200)


@bp.route("/owners/code/resend", methods=["POST"])
@require_role(Role.ADMIN)
def owner_code_resend():
    link = _pending_link()
    if link is None:
        return _back()
    wait = confirm_code.resend_wait(KIND, current_user.id)
    if wait:
        flash(f"Wait {wait} seconds before asking for a new code.", "error")
    else:
        try:
            flash(confirm_code.send(KIND, current_user, f"link:{link.id}", business=current_user.business,
                                    subject=f"Approve {link.person_name} as an owner",
                                    intro=f"You are approving {link.person_name} ({link.person_email}) as a linked owner "
                                          f"of {current_user.business.name}. To finish, enter this code:"), "info")
        except ConfirmError as e:
            flash(str(e), "error")
    return redirect(url_for("settings.owner_code"))


@bp.route("/owners/code/cancel", methods=["POST"])
@require_role(Role.ADMIN)
def owner_code_cancel():
    confirm_code.cancel()
    return _back()


@bp.route("/owners/<code>/decline", methods=["POST"])
@require_role(Role.ADMIN)
def owner_decline(code):
    link = _link(code)
    try:
        owners.decline(link, current_user)
        flash(f"Declined. {link.person_name} is told; nothing was shared.", "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/owners/<code>/end", methods=["POST"])
@require_role(Role.ADMIN)
def owner_end(code):
    link = _link(code)
    try:
        owners.end(link, "business")
        flash(f"{link.person_name} is " + ("no longer linked" if link.has_personal else "no longer listed as an owner")
              + ". What was recorded stays.", "success")
    except OwnerError as e:
        flash(str(e), "error")
    return _back()
