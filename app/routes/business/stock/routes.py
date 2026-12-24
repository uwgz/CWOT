"""Stock: products and their locations, Buy, Move, Locations, purchases (administrators edit them and mark them seen),
price and minimum level (administrators) and Property. Rules: locations.py, app/routes/business/rentals."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Location, Product, RentalItem, Role, StockMovement
from app.routes.business.stock import bp, locations
from app.routes.business.seen.services import marks
from app.utils.periods import DAY_PERIODS
from app.routes.business.stock.page import LOCATIONS_SHOWN, StockPage
from app.routes.business.stock.forms import BuyStockForm, LocationForm, MinimumForm, MoveForm, PriceForm, PurchaseEditForm
from app.routes.business.stock.types import all_types
from app.routes.business.stock.services import (StockError, buy_stock, delete_product, delete_purchase, look_alike,
                                                products_with_history, update_purchase)
from app.routes.business.notifications.services import sync_alerts
from app.routes.business.stock.pricing import settings as pricing_settings
from app.routes.business.rentals.forms import ItemForm
from app.routes.business.rentals.services import RentalError, delete_item, equipment_overview, overview, save_item
from app.utils import history
from app.utils.audit import audit
from app.utils.refs import product_or_404
from app.utils.permissions import require_role
from app.utils.tenant import get_scoped_or_404, scoped
from app.utils.money import fmt
from app.utils.money import major_number

MANAGE_ROLE = Role.MANAGER  # who may buy stock; staff can view
EDIT_ROLE = Role.ADMIN      # who may change prices and minimums, and edit or delete purchases
MOVE_ROLE = Role.STAFF      # who may move stock between locations (the people who put it on the shelves)
PLACES_ROLE = Role.MANAGER  # who may add, rename and remove locations
RENTAL_ROLE = Role.MANAGER  # who may add, change, stop and delete rental items


def _low_text(n):
    return "All items above minimum" if n == 0 else f"{n} item{'' if n == 1 else 's'} below minimum"


def _places_card(page):
    """The Locations card shows 10 (StockPage.locations_matching); the search box (?where=) finds the others by name."""
    where, found = page.locations_matching(request.args.get("where"))
    return {"places_shown": found[:LOCATIONS_SHOWN], "places_found": len(found), "places_total": len(page.locations),
            "where": where}


def _photos_of(product_ids):
    """{product id: [{code, url}]} for the camera icons in Purchases (the photos themselves load only when opened)."""
    from app.models import ProductPhoto

    out = {}
    if product_ids:
        rows = (scoped(ProductPhoto).with_entities(ProductPhoto.product_id, ProductPhoto.code)
                .filter(ProductPhoto.product_id.in_(product_ids)).order_by(ProductPhoto.id))
        for pid, code in rows:
            out.setdefault(pid, []).append({"code": code, "url": url_for("stock.product_photo", product_id=pid, code=code)})
    return out


def _tax_rates():
    from app.models import TaxRate
    from app.utils.tenant import for_business
    company = current_user.business.company                 # the company's rates, for all its branches
    return for_business(TaxRate, company.id).order_by(TaxRate.position, TaxRate.id).all()


def _default_vat_bp():
    """The default VAT (hundredths of a %) a taxable type's products carry: 0 when not registered."""
    company = current_user.business.company
    if not company.vat_registered or company.tax_added:
        return 0
    rates = _tax_rates()
    rate = next((r for r in rates if r.is_default), None) or next((r for r in rates if r.rate_bp), None)
    return (rate.rate_bp or 0) if rate else 0


def _returns(purchases, error=None, movement=None):
    """Returns on the Purchases list: what went back of each purchase and who may send it back (stock/returns.py)."""
    from app.routes.business.stock.returns import may_return, purchase_returned

    done = purchase_returned([m.id for m in purchases])
    cur = current_user.business.currency

    def data(m):
        back = done.get(m.id, {}).get("quantity", 0)
        return {"action": url_for("stock.return_purchase_route", movement_id=m.id), "no": m.txn_no or "",
                "name": m.product.name, "bought": m.quantity, "returned": back, "in_stock": m.product.quantity,
                "cost": major_number(m.unit_cost, cur), "date": m.occurred_on.isoformat()}

    return {"purchase_returns": done, "purchase_return_data": data,
            "can_return_purchase": lambda m: may_return(current_user, m.user_id),
            "return_error": error, "return_open": data(movement) if movement is not None else None}


def _render(buy_form=None, price_form=None, min_form=None, open_modal=None, edit_product=None, status=200,
            purchase_form=None, edit_purchase=None, move_form=None, location_form=None, rental_form=None,
            return_error=None, return_purchase=None, buy_type_error=None, similar=None):
    page = StockPage(current_user, search_text=request.args.get("q"), period=request.args.get("period"),
                     unseen=request.args.get("seen") == "no", type_id=request.args.get("type") or "")
    products, places, purchases = page.products, page.locations, page.listed_purchases
    buy_form = buy_form or BuyStockForm(formdata=None)
    rentals, rental_stats = overview(current_user.business_id)
    equipment, equipment_stats = equipment_overview(current_user.business_id)
    if not products and buy_form.mode.data != "new" and open_modal is None:
        buy_form.mode.data = "new"
    return render_template(
        "business/stock/index.html",
        page_title="Stock",
        page_detail=_low_text(len(page.low_products)),
        products=products,
        products_json=[{"id": p.id, "sku": p.sku, "name": p.name, "qty": p.quantity, "unit": p.unit, "cost": major_number(p.unit_cost, current_user.business.currency),
                        "min": p.min_level, "where": [[loc.id, loc.name, n] for loc, n in p.where], "made": bool(p.made)}
                       for p in products],              # Move: every product. Buy skips made ones (they come from Manufacture)
        places=places,                                   # all of them: the Move pop-up lists every location
        **_places_card(page),
        hallway=page.bulk_location,
        empty_places=page.empty_locations,
        waiting=[(p, n) for p, _, n in page.waiting_in_bulk],
        transfers=page.recent_transfers,
        move_form=move_form or MoveForm(formdata=None, prefix="move"),
        location_form=location_form or LocationForm(formdata=None, prefix="loc"),
        can_move=current_user.has_role(MOVE_ROLE),
        can_place=current_user.has_role(PLACES_ROLE),
        movements=page.recent_movements,
        stock_value=page.stock_value,
        last_purchase=page.last_purchase_date,
        low=page.low_products,
        form=buy_form,
        # Buy → New product: its type (required; it decides the tax), or a new one
        product_types=all_types(current_user.business.company.id),
        type_chosen=page.type_id,
        buy_type_chosen=request.form.get("product_type", "") if request.method == "POST" else "",
        similar=similar or [],
        buy_type_error=buy_type_error,
        vat_registered=current_user.business.company.vat_registered,
        default_vat_bp=_default_vat_bp(),
        price_form=price_form or PriceForm(formdata=None),
        min_form=min_form or MinimumForm(formdata=None),
        open_modal=open_modal,
        edit_product=edit_product,
        can_manage=current_user.has_role(MANAGE_ROLE),
        is_admin=current_user.has_role(EDIT_ROLE),
        period=page.period, period_text=page.period_text, periods=DAY_PERIODS, unseen=page.unseen,
        unseen_count=page.unseen_purchases,
        can_photo=current_user.has_role(Role.MANAGER),     # product photos: managers and administrators (photos.py)
        pricing=pricing_settings(current_user.business) if current_user.has_role(EDIT_ROLE) else None,
        tax_rates=_tax_rates() if current_user.has_role(EDIT_ROLE) and current_user.business.company.vat_registered else [],
        # products with no purchases or sales left can be deleted (administrators)
        deletable=page.deletable_product_ids,
        purchases=purchases,
        product_photos=_photos_of({p.id for p in page.products}),          # Your current stock › ⋮ › Photos
        query_text=page.search_text, close_match=page.close_match,
        seen=marks(current_user.business_id, [("purchase", m.id) for m in purchases]),
        purchase_form=purchase_form or PurchaseEditForm(formdata=None, prefix="purchase"),
        edit_purchase=edit_purchase,
        rentals=rentals, rental_stats=rental_stats, equipment=equipment, equipment_stats=equipment_stats,
        can_rent=current_user.has_role(RENTAL_ROLE),
        rental_form=rental_form or ItemForm(formdata=None, prefix="item"),
        **_returns(purchases, return_error, return_purchase),
    ), status


@bp.route("/")
@require_role(Role.STAFF)
def index():
    return _render()


@bp.route("/shelves")
@require_role(Role.STAFF)
def shelves():
    """The 3D view's data (≡ → 3D view): locations, what each holds, the products to look up, and the shelf names and
    level heights from the uploaded list."""
    return locations.shelf_map(current_user.business_id)


@bp.route("/buy", methods=["POST"])
@require_role(MANAGE_ROLE)
def buy():
    form = BuyStockForm()
    ptype, type_error = None, None
    if form.mode.data == "new":            # a new product's type: required, it decides its tax (stock/types.py)
        from app.routes.business.stock import types
        ptype, type_error = types.choose(current_user.business.company, request.form.get("product_type"))
    if form.validate_on_submit() and not type_error:
        if form.mode.data == "new" and request.form.get("checked_similar") != "1":
            similar = look_alike(current_user.business_id, form.name.data)
            if similar:                    # named like a product already here: refill it, or say it was checked
                return _render(buy_form=form, open_modal="buyModal", status=422, similar=similar)
        try:
            product, movement, is_new = buy_stock(
                current_user, mode=form.mode.data, product_id=form.product_id.data, name=form.name.data,
                quantity=form.quantity.data, unit_cost=form.unit_cost.data, purchased_on=form.purchased_on.data,
                notes=form.notes.data, ptype=ptype,
            )
        except StockError as exc:
            db.session.rollback()
            (form.name if form.mode.data == "new" else form.product_id).errors.append(str(exc))
        else:
            audit("stock_purchase", f"{product.sku} +{movement.quantity} @ {movement.unit_cost}")
            sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
            db.session.commit()
            if is_new:
                flash(f"Added {product.name} ({product.sku}) — {product.quantity:,} in stock.", "success")
            else:
                flash(f"Restocked {product.name} — now {product.quantity:,} in stock.", "success")
            flash(f"The {movement.quantity:,} just bought are in {movement.location.name}. "
                  "Press Move to put them where they belong.", "info")
            return redirect(url_for("stock.index"))
    return _render(buy_form=form, open_modal="buyModal", status=422, buy_type_error=type_error)


@bp.route("/<ref>/price", methods=["POST"])
@require_role(EDIT_ROLE)
def set_price(ref):
    product = product_or_404(ref)
    if product.made:                     # its price is chosen in Make (step 4), for good: another price is a twin
        flash(f"{product.name} is made here: its price is set when it is made (Manufacture → Make).", "error")
        return redirect(url_for("stock.index"))
    form = PriceForm()
    if form.validate_on_submit():
        product.selling_price = form.selling_price.data
        if request.form.get("product_type"):               # its type (it decides the tax: Settings → Receipts and tax)
            from app.routes.business.stock import types
            company = current_user.business.company
            ptype, _err = types.choose(company, request.form.get("product_type"))
            if ptype is not None:
                types.apply(product, company, ptype)
        business = current_user.business
        if form.transport_pct.data is not None:            # remembered for the next price and for new products
            business.price_transport_pct = float(form.transport_pct.data)
        if form.keep_pct.data is not None:
            business.price_keep_pct = float(form.keep_pct.data)
        audit("price_changed", f"{product.sku} -> {product.selling_price}")
        db.session.commit()
        flash(f"{product.name} now sells at {fmt(product.selling_price, current_user.business.currency, True)}.", "success")
        return redirect(url_for("stock.index"))
    return _render(price_form=form, open_modal="priceModal", edit_product=product, status=422)


@bp.route("/products/<ref>/history")
@require_role(Role.STAFF)
def product_history(ref):
    """The stock list › ⋮ › History: everything that happened to this SKU (in, out, moves, changes)."""
    return render_template("business/_history.html", entries=history.product_history(product_or_404(ref)))


@bp.route("/<ref>/rename", methods=["POST"])
@require_role(EDIT_ROLE)
def rename_product(ref):
    """Purchases › ⋮ › Rename item: a new name and type (may be empty) for the product, everywhere; the SKU stays the
    same. The type is part of the name ("Cement" + "Type 1" = "Cement Type 1"), so two types are two products."""
    from app.routes.business.stock.services import find_product_by_name

    product = product_or_404(ref)
    base = " ".join((request.form.get("name") or "").split())[:120]
    variant = " ".join((request.form.get("variant") or "").split())[:60] or None
    name = Product.join_name(base, variant)
    old, old_variant = product.name, product.variant
    if not base:
        flash("Write the new name.", "error")
    elif len(name) > 120:
        flash("The name and type together: at most 120 characters.", "error")
    elif name == old and variant == old_variant:
        pass
    elif (same := find_product_by_name(current_user.business_id, name, product.made)) is not None and same.id != product.id:
        flash(f"Another product is already called {same.name} ({same.sku}). Choose another name or type.", "error")
    else:
        product.name, product.variant = name, variant
        purchase = request.form.get("purchase") or ""
        if purchase.isdigit() and scoped(StockMovement).filter_by(id=int(purchase), product_id=product.id).first():
            history.log_changes("purchase", int(purchase), {"Item": old}, {"Item": name})
        history.log_changes("product", product.id, {"Name": old}, {"Name": name})
        audit("product_renamed", f"{product.sku}: {old} -> {name}")
        db.session.commit()
        flash(f"{old} is now called {name}. The SKU stays {product.sku}.", "success")
    return redirect(url_for("stock.index", q=request.args.get("q") or None))


DESCRIPTION_MAX = 1000


@bp.route("/<ref>/description", methods=["POST"])
@require_role(Role.STAFF)
def set_description(ref):
    """⋮ › Description › Edit (the stock list or a purchase): what the product is, in words (other names it goes by).
    Anyone writes the first one; only administrators change or remove it. One per product: every line of the SKU."""
    product = product_or_404(ref)
    text = (request.form.get("description") or "").replace("\r\n", "\n").strip()[:DESCRIPTION_MAX]
    old = product.description or ""
    if old and not current_user.has_role(EDIT_ROLE):
        abort(403)
    if text != old:
        history.log_changes("product", product.id, {"Description": old or "—"}, {"Description": text or "—"})
        product.description = text or None
        purchase = request.form.get("purchase") or ""
        if purchase.isdigit() and scoped(StockMovement).filter_by(id=int(purchase), product_id=product.id).first():
            history.log_changes("purchase", int(purchase), {"Description": old or "—"}, {"Description": text or "—"})
        audit("product_description", f"{product.sku}")
        db.session.commit()
        flash(f"Description of {product.name} saved." if text else f"Description of {product.name} removed.", "success")
    return redirect(url_for("stock.index", q=request.args.get("q") or None))


@bp.route("/<ref>/minimum", methods=["POST"])
@require_role(EDIT_ROLE)
def set_minimum(ref):
    product = product_or_404(ref)
    form = MinimumForm()
    if form.validate_on_submit():
        product.min_level = form.min_level.data
        audit("minimum_changed", f"{product.sku} -> {product.min_level}")
        sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
        db.session.commit()
        flash(f"Minimum for {product.name} set to {product.min_level:,}.", "success")
        return redirect(url_for("stock.index"))
    return _render(min_form=form, open_modal="minModal", edit_product=product, status=422)


@bp.route("/purchases/<int:movement_id>/return", methods=["POST"])
@require_role(Role.STAFF)
def return_purchase_route(movement_id):
    """Items of a purchase go back to the supplier: out of stock, and the supplier's money back. Only the person who
    recorded the purchase, or an administrator (stock/returns.py)."""
    from datetime import date as _date

    from app.routes.business.stock.returns import ReturnError, may_return, return_purchase

    movement = _purchase_or_404(movement_id)
    if not may_return(current_user, movement.user_id):
        abort(403)
    if not (request.form.get("reason") or "").strip() and not request.environ.get("cw.bridged"):
        return _render(open_modal="purchaseReturnModal", status=422, return_error="Say why they go back, e.g. damaged.",
                       return_purchase=movement)
    try:
        occurred_on = _date.fromisoformat(request.form.get("occurred_on") or "")
    except ValueError:
        occurred_on = None
    raw = (request.form.get("quantity") or "").replace(",", "").strip()
    try:
        ret = return_purchase(current_user, movement, quantity=int(raw) if raw.isdigit() else 0,
                              occurred_on=occurred_on, reason=request.form.get("reason") or "")
    except (ReturnError, locations.LocationError) as exc:
        db.session.rollback()
        return _render(open_modal="purchaseReturnModal", status=422, return_error=str(exc),
                       return_purchase=_purchase_or_404(movement_id))
    audit("purchase_return", f"{ret.txn_no} of {movement.txn_no}: {ret.quantity}, {ret.refund}")
    sync_alerts(current_user.business_id)
    db.session.commit()
    flash(f"{ret.txn_no}: {ret.quantity:,} {movement.product.name} sent back, out of stock. "
          f"{fmt(ret.refund, current_user.business.currency, True)} back from the supplier (in Finance).", "success")
    return redirect(url_for("stock.index"))


def _purchase_or_404(movement_id):
    movement = get_scoped_or_404(StockMovement, movement_id)
    if movement.kind not in ("purchase", "opening"):        # sales and audit corrections are not purchases
        abort(404)
    return movement


@bp.route("/purchases/<int:movement_id>/history")
@require_role(Role.STAFF)
def purchase_history(movement_id):
    """⋮ › History of a purchase (the History pop-up)."""
    return render_template("business/_history.html", entries=history.purchase_history(_purchase_or_404(movement_id)))


@bp.route("/purchases/<int:movement_id>/edit", methods=["POST"])
@require_role(EDIT_ROLE)
def edit_purchase(movement_id):
    movement = _purchase_or_404(movement_id)
    form = PurchaseEditForm(prefix="purchase")
    if form.validate_on_submit():
        was = history.purchase_snapshot(movement)
        try:
            product = update_purchase(current_user, movement, quantity=form.quantity.data, unit_cost=form.unit_cost.data,
                                      occurred_on=form.occurred_on.data, note=form.note.data)
        except StockError as exc:
            db.session.rollback()
            movement = _purchase_or_404(movement_id)
            form.quantity.errors = list(form.quantity.errors) + [str(exc)]
        else:
            history.log_changes("purchase", movement.id, was, history.purchase_snapshot(movement))
            audit("purchase_edited", f"{product.sku} {movement.quantity} @ {movement.unit_cost}")
            sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
            db.session.commit()
            flash(f"Purchase of {product.name} updated — now {product.quantity:,} in stock.", "success")
            return redirect(url_for("stock.index"))
    return _render(purchase_form=form, open_modal="purchaseModal", edit_purchase=movement, status=422)


@bp.route("/purchases/<int:movement_id>/delete", methods=["POST"])
@require_role(EDIT_ROLE)
def delete_purchase_route(movement_id):
    movement = _purchase_or_404(movement_id)
    name = movement.product.name
    try:
        history.forget("purchase", movement.id)
        product = delete_purchase(current_user, movement)
    except StockError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return redirect(url_for("stock.index"))
    audit("purchase_deleted", f"{product.sku}")
    sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
    db.session.commit()
    flash(f"Purchase of {name} deleted — {product.quantity:,} left in stock."
          + (" Nothing else was bought or sold: remove the product with its 🗑 button if you don't need it."
             if product.id not in products_with_history(current_user.business_id) else ""), "success")
    return redirect(url_for("stock.index"))


@bp.route("/<ref>/delete", methods=["POST"])
@require_role(EDIT_ROLE)
def delete_product_route(ref):
    """Remove a product that has no purchases or sales left."""
    product = product_or_404(ref)
    name, sku = product.name, product.sku
    try:
        delete_product(current_user, product)
    except StockError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return redirect(url_for("stock.index"))
    audit("product_deleted", f"{sku} {name}")
    db.session.commit()
    flash(f"{name} was removed from your stock list.", "success")
    return redirect(url_for("stock.index"))


# ---------------------------------------------------------------- locations
def _own_location(location_id):
    if not (location_id or "").isdigit():
        abort(404)
    return get_scoped_or_404(Location, int(location_id))


@bp.route("/move", methods=["POST"])
@require_role(MOVE_ROLE)
def move():
    """Move stock from one location to another. Into a location that already has it: a refill."""
    form = MoveForm(prefix="move")
    if form.validate_on_submit():
        product = get_scoped_or_404(Product, int(form.product_id.data))
        source = _own_location(form.from_location.data)
        try:
            if form.to_location.data == "new":
                destination = locations.create_location(current_user.business_id, form.new_location.data)
            else:
                destination = _own_location(form.to_location.data)
            transfer = locations.move(current_user, product, source, destination, form.quantity.data)
        except locations.LocationError as exc:
            db.session.rollback()
            form.quantity.errors = list(form.quantity.errors) + [str(exc)]
        else:
            audit("stock_moved", f"{product.sku} {transfer.quantity} {transfer.from_name} -> {transfer.to_name}")
            db.session.commit()
            what = "Refilled" if transfer.refill else "Moved"
            flash(f"{what} {transfer.to_name}: {transfer.quantity:,} {product.name} from {transfer.from_name}.", "success")
            return redirect(url_for("stock.index"))
    return _render(move_form=form, open_modal="moveModal", status=422)


@bp.route("/locations", methods=["POST"])
@require_role(PLACES_ROLE)
def save_location():
    """Add a location, or rename one."""
    form = LocationForm(prefix="loc")
    if form.validate_on_submit():
        try:
            if form.location_id.data:
                location = _own_location(form.location_id.data)
                old = location.name
                locations.rename_location(location, form.name.data)
                message = f"{old} is now called {location.name}."
            else:
                location = locations.create_location(current_user.business_id, form.name.data)
                message = f"Location {location.name} added. Move stock into it with Move."
        except locations.LocationError as exc:
            db.session.rollback()
            form.name.errors = list(form.name.errors) + [str(exc)]
        else:
            audit("location_saved", location.name)
            db.session.commit()
            flash(message, "success")
            return redirect(url_for("stock.index"))
    return _render(location_form=form, open_modal="locationModal", status=422)


@bp.route("/locations/upload", methods=["POST"])
@require_role(PLACES_ROLE)
def upload_locations():
    """Add many locations from a JSON file (or, from the Windows app, its text in "list")."""
    file = request.files.get("file")
    raw = file.read(locations.MAX_FILE_BYTES + 1) if file and file.filename else (request.form.get("list") or "").encode()
    try:
        names, heights, shelves = locations.read_upload(raw)
        created, existing = locations.create_many(current_user.business_id, names)
        locations.set_heights(current_user.business_id, heights, shelves)
    except locations.LocationError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return redirect(url_for("stock.index"))
    if created or heights or shelves:
        audit("locations_uploaded", f"{len(created)} added, {len(existing)} already there, {len(heights)} heights, "
                                    f"{len(shelves)} shelf names")
        db.session.commit()
    skipped = f" {len(existing):,} were already there." if existing else ""
    under = locations.covered(current_user.business_id, created)
    if under:
        flash("Some wide places lie over places already there: " + "; ".join(
            f"{wide} over {', '.join(names)}" for wide, names in list(under.items())[:5])
              + ". Move their stock into the wide place, then delete them.", "info")
    tall = f" {len(heights)} level height{'' if len(heights) == 1 else 's'} set for the 3D view." if heights else ""
    if shelves:
        tall += f" {len(shelves)} shelf name{'' if len(shelves) == 1 else 's'} set."
    if created:
        flash(f"{len(created):,} location{'' if len(created) == 1 else 's'} added.{skipped}{tall}", "success")
    elif heights or shelves:
        flash(f"No new locations: all {len(existing):,} are already there.{tall}", "success")
    else:
        flash(f"Nothing to add: all {len(existing):,} locations in the file are already there.", "info")
    return redirect(url_for("stock.index"))


@bp.route("/locations/example.json")
@require_role(PLACES_ROLE)
def locations_example():
    """An example file to start from."""
    import json
    from io import BytesIO

    from flask import send_file

    body = json.dumps(locations.EXAMPLE, indent=2, ensure_ascii=False) + "\n"
    return send_file(BytesIO(body.encode()), mimetype="application/json", as_attachment=True,
                     download_name="locations-example.json", max_age=0)


@bp.route("/locations/labels.pdf")
@require_role(Role.STAFF)
def location_labels():
    """Stickers for the locations: every name in capitals, as many per page as the sticker size allows
    (Locations → Print labels; app/routes/business/stock/labels.py)."""
    from io import BytesIO

    from flask import send_file

    from app.routes.business.stock import labels

    try:
        settings = labels.clean(request.args)
    except labels.LabelError as exc:
        flash(str(exc), "error")
        return redirect(url_for("stock.index", _anchor="locations"))
    rows = locations.location_summary(current_user.business_id)
    if request.args.get("which") == "stocked":
        rows = [r for r in rows if r[2] > 0]
    names = [loc.name for loc, _, _ in sorted(rows, key=lambda t: (not t[0].is_bulk, t[0].name.lower()))]
    pdf = labels.render(names, settings, title=f"{current_user.business.name} · location labels")
    return send_file(BytesIO(pdf), mimetype="application/pdf", download_name="location-labels.pdf", max_age=0)


@bp.route("/locations/delete", methods=["POST"])
@require_role(PLACES_ROLE)
def delete_location():
    location = _own_location(request.form.get("location_id"))
    name = location.name
    try:
        locations.delete_location(location)
    except locations.LocationError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    else:
        audit("location_removed", name)
        db.session.commit()
        flash(f"Location {name} removed.", "success")
    return redirect(url_for("stock.index"))


@bp.route("/locations/delete-empty", methods=["POST"])
@require_role(PLACES_ROLE)
def delete_empty_locations():
    gone = locations.delete_empty(current_user.business_id)
    if not gone:
        flash("No empty locations: every location holds stock.", "info")
        return redirect(url_for("stock.index", _anchor="locations"))
    audit("locations_removed", f"{len(gone)} empty: " + ", ".join(gone[:20]) + (" …" if len(gone) > 20 else ""))
    db.session.commit()
    flash(f"{len(gone):,} empty location{'' if len(gone) == 1 else 's'} deleted.", "success")
    return redirect(url_for("stock.index", _anchor="locations"))


# ---- property: rental property (rented out instead of sold) and business equipment -------------------

def _back_to_rentals():
    return redirect(url_for("stock.index", _anchor="rentals"))


@bp.route("/rentals", methods=["POST"])
@require_role(RENTAL_ROLE)
def save_rental():
    form = ItemForm(prefix="item")
    item = get_scoped_or_404(RentalItem, int(form.item_id.data)) if (form.item_id.data or "").isdigit() else None
    if form.validate_on_submit():
        try:
            item = save_item(current_user, item, name=form.name.data, quantity=form.quantity.data, rate=form.rate.data or 0,
                             rate_unit=form.rate_unit.data, cost=form.cost.data or 0, acquired_on=form.acquired_on.data,
                             note=form.note.data, paid_now=True, kind=form.kind.data,
                             useful_months=form.useful_months)   # recorded in Finance as property, spread over its life
        except RentalError as e:
            db.session.rollback()
            target = getattr(form, e.field or "name", form.name)
            target.errors = list(target.errors) + [str(e)]
        else:
            audit("rental.item", f"{item.kind_label}: {item.name} · {item.quantity} · "
                                 f"{fmt(item.cost, current_user.business.currency)}")
            db.session.commit()
            flash(f"{item.name} saved." if form.item_id.data
                  else f"{item.name} added to your equipment." if item.is_equipment
                  else f"{item.name} added. Record its rent in Finance → Rental.", "success")
            return _back_to_rentals()
    return _render(rental_form=form, open_modal="rentalModal", status=422)


@bp.route("/rentals/<int:item_id>/active", methods=["POST"])
@require_role(RENTAL_ROLE)
def toggle_rental(item_id):
    item = get_scoped_or_404(RentalItem, item_id)
    item.is_active = not item.is_active
    audit("rental.active", f"{item.name} -> {'on' if item.is_active else 'off'}")
    db.session.commit()
    flash(f"{item.name} is " + ("rented out again." if item.is_active else "no longer rented out (its history is kept)."), "success")
    return _back_to_rentals()


@bp.route("/rentals/<int:item_id>/delete", methods=["POST"])
@require_role(RENTAL_ROLE)
def delete_rental(item_id):
    item = get_scoped_or_404(RentalItem, item_id)
    name = item.name
    try:
        delete_item(item)
    except RentalError as e:
        flash(str(e), "error")
        return _back_to_rentals()
    audit("rental.item_deleted", name)
    db.session.commit()
    flash(f"{name} deleted.", "success")
    return _back_to_rentals()
