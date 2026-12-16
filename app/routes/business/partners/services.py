"""Saving a partner: the same for the Partners page, the Org chart and the Windows app."""
from flask_login import current_user

from app.extensions import db
from app.models import Partner
from app.utils.audit import audit


def apply_form(partner, form):
    """Copy the form into the partner (new when None)."""
    is_new = partner is None
    if is_new:
        partner = Partner(business_id=current_user.business_id)
        db.session.add(partner)
    partner.name, partner.kind = form.name.data, form.kind.data
    partner.note = form.note.data or None
    partner.phone = form.phone.data or None
    partner.email = (form.email.data or "").lower() or None
    partner.address = form.address.data or None
    audit("partner_added" if is_new else "partner_edited", f"{partner.name} ({partner.kind})")
    return partner, is_new


def remove(partner):
    name = partner.name
    db.session.delete(partner)
    audit("partner_removed", name)
    return name
