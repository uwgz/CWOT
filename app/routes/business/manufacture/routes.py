"""Manufacture (/<business>/manufacture), only when Settings → Manufacturing is on (else 404). Recipes:
administrators; Make: managers and up; cancel a run: administrators. Rules: stock/making.py."""
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import ProductionRun, Recipe, Role
from app.routes.business.manufacture import bp
from app.routes.business.manufacture.page import ManufacturePage
from app.routes.business.notifications.services import sync_alerts
from app.routes.business.stock import making
from app.routes.business.stock.locations import LocationError
from app.utils.audit import audit
from app.utils.money import AmountError, major_number, parse
from app.utils.periods import DAY_PERIODS
from app.utils.permissions import require_role
from app.utils.refs import product_or_404
from app.utils.tenant import scoped

PAGE_ROLE = Role.MANAGER     # who sees the page (and makes: the same people who buy stock)
RECIPE_ROLE = Role.MANAGER   # who writes and removes recipes
MAKE_ROLE = Role.MANAGER     # who records a production run
CANCEL_ROLE = Role.MANAGER   # who cancels a run (made by mistake)
DELETE_ROLE = Role.ADMIN     # who deletes a cancelled run from the list


def _on():
    if not making.enabled(current_user.business):
        abort(404)


def _page(open_modal=None, error=None, draft=None, status=200):
    cur = current_user.business.currency
    page = ManufacturePage(current_user, days=request.args.get("days"))
    recipes, runs, products = page.recipes, page.listed_runs, page.products
    return render_template(
        "business/manufacture/index.html", page_title="Manufacture", page_detail=page.period_label,
        periods=DAY_PERIODS, days=page.days, period_label=page.period_label,
        report=page.report, runs=runs, recipes=recipes, products=products,
        recipe_costs=page.recipe_costs,
        recipe_products={r.product_id for r in recipes},
        can_recipe=current_user.has_role(RECIPE_ROLE), can_make=current_user.has_role(MAKE_ROLE),
        can_cancel=current_user.has_role(CANCEL_ROLE),
        is_admin=current_user.has_role(DELETE_ROLE),
        open_modal=open_modal, making_error=error, making_draft=draft, today_iso=date.today().isoformat(),
        # Make again: a run's batches, inputs really used, amounts and other costs, to fill the Make pop-up with
        make_again={run.id: {"no": run.txn_no, "batches": run.batches, "made": run.made, "spoiled": run.spoiled,
                             "other_cost": major_number(run.other_cost, cur) if run.other_cost else "",
                             "other_note": run.other_note or "", "note": run.note or "",
                             "lines": [{"product_id": u.product_id, "quantity": u.quantity} for u in run.used if u.quantity]}
                    for run in runs},
        # threads between "What each product really cost" and "Inputs used": {product id: [input ids its runs used]}
        thread_links=thread_links(runs),
        # for the pop-ups' scripts: every product (to pick inputs) and every recipe (to fill Make)
        making_json={
            "products": [{"id": p.id, "name": p.name, "sku": p.sku, "unit": p.unit, "qty": p.quantity,
                          "cost": major_number(p.average_cost, cur),
                          "price": major_number(p.selling_price, cur) if p.selling_price else 0} for p in products],
            "recipes": [{"ref": r.product.sku, "product_id": r.product_id, "name": r.product.name, "unit": r.product.unit,
                         "makes": r.makes, "note": r.note or "", "price": major_number(r.product.selling_price, cur),
                         "inputs": [{"product_id": i.product_id, "quantity": i.quantity} for i in r.inputs]}
                        for r in recipes],
        },
    ), status


@bp.route("/")
@require_role(PAGE_ROLE)
def index():
    _on()
    return _page()


def _number(name, default=None):
    raw = (request.form.get(name) or "").replace(",", "").strip()
    if raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return -1


def _lines():
    """The input rows of the pop-up: [(product id, quantity)]."""
    out = []
    for pid, qty in zip(request.form.getlist("input_product"), request.form.getlist("input_qty")):
        if not (pid or "").strip():
            continue
        try:
            out.append((pid, int((qty or "").replace(",", "").strip() or 0)))
        except ValueError:
            out.append((pid, 0))
    return out


def _recipe_of(ref):
    product = product_or_404(ref)
    return scoped(Recipe).filter(Recipe.product_id == product.id).first() or abort(404)


def _back(anchor=None):
    nxt = request.form.get("next") or ""
    if nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return redirect(url_for("manufacture.index", _anchor=anchor))


def thread_links(runs):
    links = {}
    for run in runs:
        if run.cancelled_at:
            continue
        ids = links.setdefault(str(run.product_id), [])
        for u in run.used:
            if u.quantity and str(u.product_id) not in ids:
                ids.append(str(u.product_id))
    return links


@bp.route("/recipe", methods=["POST"])
@require_role(RECIPE_ROLE)
def save_recipe():
    _on()
    ref = (request.form.get("recipe") or "").strip()
    recipe = _recipe_of(ref) if ref else None
    draft = {"recipe": ref, "mode": request.form.get("mode") or "pick", "product_id": request.form.get("product_id") or "",
             "name": request.form.get("name") or "", "makes": request.form.get("makes") or "",
             "note": request.form.get("note") or "", "lines": [{"product_id": p, "quantity": q} for p, q in _lines()]}
    if not draft["note"].strip() and not request.environ.get("cw.bridged"):   # the website asks for a note (the app: not)
        return _page("recipeModal", "Write a note: how it is made, e.g. bake 35 minutes at 200°.", draft, 422)
    try:
        recipe = making.save_recipe(
            current_user, recipe=recipe, product_id=draft["product_id"] if draft["mode"] != "new" else None,
            new_name=draft["name"].strip() if draft["mode"] == "new" else None,
            makes=_number("makes"), lines=_lines(), note=draft["note"])
    except making.MakeError as exc:
        db.session.rollback()
        return _page("recipeModal", str(exc), draft, 422)
    audit("recipe_saved", f"{recipe.product.sku} makes {recipe.makes}: "
          + ", ".join(f"{i.product.sku} {i.quantity}" for i in recipe.inputs))
    db.session.commit()
    flash(f"Recipe saved: one batch makes {recipe.makes:,} {recipe.product.name}. Press Make when you produce it.", "success")
    return _back("recipes")


@bp.route("/recipe/delete", methods=["POST"])
@require_role(RECIPE_ROLE)
def delete_recipe():
    _on()
    recipe = _recipe_of(request.form.get("recipe"))
    name = recipe.product.name
    making.delete_recipe(recipe)
    audit("recipe_deleted", name)
    db.session.commit()
    flash(f"The recipe for {name} was removed. {name} and what was already made stay.", "success")
    return _back("recipes")


@bp.route("/make", methods=["POST"])
@require_role(MAKE_ROLE)
def make():
    _on()
    ref = (request.form.get("recipe") or "").strip()
    draft = {k: request.form.get(k) or "" for k in ("recipe", "batches", "made", "spoiled", "other_cost", "other_note",
                                                    "occurred_on", "note")}
    draft["lines"] = [{"product_id": p, "quantity": q} for p, q in _lines()]
    if not ref:
        return _page("makeModal", "Pick what you made.", draft, 422)
    recipe = _recipe_of(ref)
    try:
        occurred_on = date.fromisoformat(draft["occurred_on"]) if draft["occurred_on"] else date.today()
    except ValueError:
        return _page("makeModal", "Pick a date.", draft, 422)
    if occurred_on > date.today():
        return _page("makeModal", "The date can't be in the future.", draft, 422)
    website = not request.environ.get("cw.bridged")          # (the Windows app keeps its own rules)
    if website and not draft["other_cost"].strip():
        return _page("makeModal", "Other costs: type 0 if there were none.", draft, 422)
    try:
        other = parse(draft["other_cost"], current_user.business.currency) if draft["other_cost"].strip() else 0
    except AmountError as exc:
        return _page("makeModal", f"Other costs: {exc}.", draft, 422)
    if website and other and not draft["other_note"].strip():
        return _page("makeModal", "Other costs: say what they were, e.g. firewood.", draft, 422)
    if website and not draft["note"].strip():
        return _page("makeModal", "Write a note about this run, e.g. morning batch, oven 2.", draft, 422)
    try:
        run = making.make(current_user, recipe, batches=_number("batches", 1), lines=_lines(), made=_number("made"),
                          spoiled=_number("spoiled", 0), other_cost=other, other_note=draft["other_note"],
                          occurred_on=occurred_on, note=draft["note"])
    except (making.MakeError, LocationError) as exc:
        db.session.rollback()
        return _page("makeModal", str(exc), draft, 422)
    audit("production_run", f"{run.txn_no} {run.product.sku} +{run.good} ({run.spoiled} spoiled) cost {run.total_cost}")
    sync_alerts(current_user.business_id)      # inputs may now be below their minimum
    db.session.commit()
    flash(f"{run.txn_no}: {run.good:,} {run.product.name} added to stock"
          + (f" ({run.spoiled:,} spoiled)" if run.spoiled else "") + ". They are in Bulk H/W: on the Stock page, press "
          "Move to put them where they belong.", "success")
    return _back("runs")


@bp.route("/delete", methods=["POST"])
@require_role(DELETE_ROLE)
def delete_run():
    """A cancelled run, removed from the list (administrators)."""
    _on()
    number = (request.form.get("run") or "").strip().upper()
    run = scoped(ProductionRun).filter(ProductionRun.txn_no == number).first() or abort(404)
    try:
        making.delete_run(run)
    except making.MakeError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back("runs")
    audit("production_deleted", number)
    db.session.commit()
    flash(f"{number} deleted.", "success")
    return _back("runs")


@bp.route("/cancel", methods=["POST"])
@require_role(CANCEL_ROLE)
def cancel_run():
    _on()
    number = (request.form.get("run") or "").strip().upper()
    run = scoped(ProductionRun).filter(ProductionRun.txn_no == number).first() or abort(404)
    try:
        making.cancel(current_user, run)
    except (making.MakeError, LocationError) as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back("runs")
    audit("production_cancelled", f"{run.txn_no} {run.product.sku}")
    sync_alerts(current_user.business_id)
    db.session.commit()
    flash(f"{run.txn_no} cancelled: its inputs are back in stock and the {run.product.name} it made are out.", "success")
    return _back("runs")
