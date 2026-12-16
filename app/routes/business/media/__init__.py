"""Business logos and profile pictures (app/utils/images.py makes them; they are kept in Vercel Blob, see
app/utils/blobstore.py)."""
from io import BytesIO

from flask import Blueprint, abort, request, send_file
from flask_login import current_user

from app.extensions import db
from app.models import Business, User

bp = Blueprint("media", __name__, url_prefix="/media")


def _send(data, mimetype):
    response = send_file(BytesIO(data), mimetype=mimetype, max_age=0)
    # the address carries ?v=<version>, which changes at every upload, so a copy can be kept for long
    response.headers["Cache-Control"] = ("public" if mimetype == "image/png" else "private") + ", max-age=31536000, immutable" \
        if request.args.get("v") else "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.route("/logo/<username>.png")
def logo(username):
    """A business's logo. Public: it is shown on its sign-in page, before anyone has signed in."""
    from flask import redirect

    from app.utils import blobstore

    business = Business.query.filter_by(username=(username or "").lower()).first()
    if business is None or not business.logo_version:
        abort(404)
    # a public Blob store: redirect to the logo's own address; otherwise read it here
    stored = db.session.query(blobstore.raw(Business.logo)).filter(Business.id == business.id).scalar()
    url = blobstore.url_of(stored)
    if url and blobstore.access() == "public" and blobstore.mode() == "blob":
        response = redirect(url, 302)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if request.args.get("v") else "no-cache"
        return response
    data = business.logo
    if not data:                                     # not in Vercel Blob: no logo
        abort(404)
    return _send(data, "image/png")


@bp.route("/share/<username>.png")
def share_picture(username):
    """The picture of the business's link preview. Public like its logo (only active businesses)."""
    from app.utils.colors import DEFAULT_BAR
    from app.utils.images import share_png

    business = Business.query.filter_by(username=(username or "").lower(), is_active=True).first()
    if business is None:
        abort(404)
    logo = business.logo if business.logo_version else None
    return _send(share_png(logo, business.name, business.bar_color or DEFAULT_BAR), "image/png")


@bp.route("/photo/<int:user_id>.jpg")
def photo(user_id):
    """A profile picture: only for people signed in to the same business."""
    if not current_user.is_authenticated or getattr(current_user, "kind", "") != "business":
        abort(404)
    user = db.session.get(User, user_id)
    if user is None or user.business_id != current_user.business_id or not user.photo_version:
        abort(404)
    data = user.photo
    if not data:
        abort(404)
    return _send(data, "image/jpeg")


def logo_url(business):
    """The business's logo address, or None (then CountWell One's is shown)."""
    from flask import url_for

    business = getattr(business, "company", business)        # a branch shows its company's logo
    if business is None or not getattr(business, "logo_version", None):
        return None
    return url_for("media.logo", username=business.username, v=business.logo_version)


def photo_url(user):
    from flask import url_for

    if user is None or not getattr(user, "photo_version", None):
        return None
    return url_for("media.photo", user_id=user.id, v=user.photo_version)


SHARE_DEFAULT = "Welcome to {name}."


def share_text(business):
    return business.share_text or SHARE_DEFAULT.format(name=business.name)


def business_share(business):
    """What a link preview shows for /<business>/…: its name, its picture and its own text — nothing else.
    The picture's address changes when the logo or the top bar colour does, so apps fetch the new one."""
    from flask import request, url_for

    version = f"{business.logo_version or 0}{(business.bar_color or '').lstrip('#')}"
    return {"title": business.name, "site": business.name, "text": share_text(business),
            "url": request.url_root.rstrip("/") + f"/{business.username}",
            "image": url_for("media.share_picture", username=business.username, v=version, _external=True),
            "alt": business.name}
