"""Product photos (up to 4): everyone who sees purchases looks, administrators add and remove
(stock/_photos_modal.html, via fetch)."""
import secrets

from flask import Response, abort, jsonify, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Product, ProductPhoto, Role
from app.models.business.stock import PRODUCT_PHOTOS
from app.routes.business.stock import bp
from app.utils.audit import audit
from app.utils.i18n import translate
from app.utils.images import ImageError, product_jpeg
from app.utils.permissions import require_role
from app.utils.tenant import scoped

VIEW_ROLE, EDIT_ROLE = Role.STAFF, Role.MANAGER      # everyone sees the photos; managers and administrators add and remove them


def _product(product_id):
    return scoped(Product).filter(Product.id == product_id).first_or_404()


def photo_list(product):
    return [{"code": p.code, "url": url_for("stock.product_photo", product_id=product.id, code=p.code)}
            for p in product.photos]


def _answer(product, status=200, error=None):
    return jsonify(ok=error is None, error=translate(error) if error else None, photos=photo_list(product),
                   most=PRODUCT_PHOTOS), status


@bp.route("/products/<int:product_id>/photos/<code>.jpg")
@require_role(VIEW_ROLE)
def product_photo(product_id, code):
    p = scoped(ProductPhoto).filter(ProductPhoto.product_id == product_id, ProductPhoto.code == code).first_or_404()
    data = p.data
    if not data:                                          # only photos in Vercel Blob exist
        abort(404)
    # the address changes with every new photo, so the browser can keep it
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@bp.route("/products/<int:product_id>/photos", methods=["POST"])
@require_role(EDIT_ROLE)
def add_product_photo(product_id):
    product = _product(product_id)
    if len(product.photos) >= PRODUCT_PHOTOS:
        return _answer(product, 422, f"A product can have at most {PRODUCT_PHOTOS} photos. Remove one first.")
    try:
        data = product_jpeg(request.files.get("photo"))       # 1200 × 900: all the same shape
    except ImageError as e:
        return _answer(product, 422, str(e))
    db.session.add(ProductPhoto(business_id=product.business_id, product_id=product.id, code=secrets.token_hex(8),
                                size=len(data), data=data, user_id=current_user.id))
    audit("product.photo_add", f"{product.name} ({product.sku})")
    db.session.commit()
    db.session.refresh(product)
    return _answer(product)


@bp.route("/products/<int:product_id>/photos/<code>/delete", methods=["POST"])
@require_role(EDIT_ROLE)
def delete_product_photo(product_id, code):
    product = _product(product_id)
    p = scoped(ProductPhoto).filter(ProductPhoto.product_id == product.id, ProductPhoto.code == code).first_or_404()
    db.session.delete(p)
    audit("product.photo_delete", f"{product.name} ({product.sku})")
    db.session.commit()
    db.session.refresh(product)
    return _answer(product)
