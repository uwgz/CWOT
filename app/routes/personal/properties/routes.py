"""Properties page: house, land, vehicle … with values, and their proof-of-purchase PDFs."""
from flask import Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.models import PersonalProperty, PersonalPropertyDocument
from app.models.personal.property import AssetType
from app.routes.personal.properties import bp
from app.routes.personal.properties import services
from app.routes.personal.properties.forms import PropertyForm
from app.routes.personal.properties.services import PropertyError
from app.utils.currency import to_base
from app.utils.forms import first_error
from app.utils.permissions import personal_login_required


def _back():
    return redirect(url_for("personal.properties.index"))


def _own_property_or_404(pid):
    return PersonalProperty.query.filter_by(id=pid, user_id=current_user.id).first_or_404()


def _own_document_or_404(pid, did):
    return PersonalPropertyDocument.query.filter_by(id=did, property_id=pid, user_id=current_user.id).first_or_404()


@bp.route("")
@personal_login_required
def index():
    rows = services.property_rows(current_user)
    for r in rows:
        for d in r["docs"]:
            d["url"] = url_for("personal.properties.view_document", pid=r["id"], did=d["id"])
            d["delete"] = url_for("personal.properties.delete_document", pid=r["id"], did=d["id"])
    cost = sum(to_base(r["purchase_value"], r["currency"]) for r in rows)
    return render_template("personal/properties/index.html", rows=rows, value=sum(r["base"] for r in rows),
                           cost=cost, kinds=AssetType.values())


@bp.route("/new", methods=["POST"])
@personal_login_required
def create():
    form = PropertyForm()
    try:
        if not form.validate_on_submit():
            raise PropertyError(f"Property not saved. {first_error(form)}")
        n = services.create_property(current_user, request.files.getlist("documents"), **form.values())
        flash("Property added." if n else "Property added. Upload its proof of purchase when you can.")
    except PropertyError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:pid>/edit", methods=["POST"])
@personal_login_required
def edit(pid):
    prop = _own_property_or_404(pid)
    form = PropertyForm()
    if form.validate_on_submit():
        services.update_property(prop, **form.values())
        flash("Property updated.")
    else:
        flash(f"Property not updated. {first_error(form)}")
    return _back()


@bp.route("/<int:pid>/delete", methods=["POST"])
@personal_login_required
def delete(pid):
    services.delete_property(_own_property_or_404(pid))
    flash("Property deleted.")
    return _back()


@bp.route("/<int:pid>/documents", methods=["POST"])
@personal_login_required
def upload_documents(pid):
    prop = _own_property_or_404(pid)
    try:
        n = services.add_documents(current_user, prop, request.files.getlist("documents"))
        flash(f"{n} document{'s' if n != 1 else ''} added.")
    except PropertyError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:pid>/documents/<int:did>")
@personal_login_required
def view_document(pid, did):
    d = _own_document_or_404(pid, did)
    kind = "attachment" if request.args.get("download") else "inline"
    data = d.data
    if not data:                                     # only files in Vercel Blob exist
        abort(404)
    resp = Response(data, mimetype="application/pdf",
                    headers={"Content-Disposition": f'{kind}; filename="{d.filename}"'})
    resp.headers["Content-Security-Policy"] = "frame-ancestors 'none'"   # opened in its own tab, never inside a page
    return resp


@bp.route("/<int:pid>/documents/<int:did>/delete", methods=["POST"])
@personal_login_required
def delete_document(pid, did):
    services.delete_document(_own_document_or_404(pid, did))
    flash("Document deleted.")
    return _back()
