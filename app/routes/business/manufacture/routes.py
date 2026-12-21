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
from app.routes.business.stock import make_steps, making
from app.routes.business.stock.locations import LocationError
from app.utils.audit import audit
from app.utils.money import AmountError, major_number, parse
from app.utils.periods import DAY_PERIODS
from app.utils.permissions import require_role
from app.utils.refs import product_or_404
from app.utils.tenant import scoped
from app.utils.timezones import business_today

PAGE_ROLE = Role.MANAGER     # who sees the page (and makes: the same people who buy stock)
RECIPE_ROLE = Role.MANAGER   # who writes and removes recipes
MAKE_ROLE = Role.MANAGER     # who records a production run
CANCEL_ROLE = Role.MANAGER   # who cancels a run (made by mistake)
DELETE_ROLE = Role.ADMIN     # who deletes a cancelled run from the list


def _on():
    if not making.enabled(current_user.business):
        abort(404)


def _types():
    from app.routes.business.stock.types import all_types

    return all_types(current_user.business.company.id)


def _page(open_modal=None, error=None, draft=None, status=200, step=None):
    cur = current_user.business.currency
    page = ManufacturePage(current_user, days=request.args.get("days"))
    recipes, runs, products = page.recipes, page.listed_runs, page.products
    return render_template(
        "business/manufacture/index.html", page_title="Manufacture", page_detail=page.period_label,
        periods=DAY_PERIODS, days=page.days, period_label=page.period_label,
        report=page.report, runs=runs, recipes=recipes, products=products,
        recipe_costs=page.recipe_costs,
        recipe_products={r.product_id for r in recipes},
        used_recipes={r.id for r in recipes if making.used(r)},         # locked: they made something
        made_products=[p for p in products if p.made],      # Remake a product: only those made here, never bought
        product_types=_types(),
        can_recipe=current_user.has_role(RECIPE_ROLE), can_make=current_user.has_role(MAKE_ROLE),
        can_cancel=current_user.has_role(CANCEL_ROLE),
        is_admin=current_user.has_role(DELETE_ROLE),
        open_modal=open_modal, making_error=error, making_draft=draft, today_iso=business_today().isoformat(),
        # Make, step by step: each recipe's run in progress (how many steps are done), and the one open now
        drafts={d.recipe_id: d for d in make_steps.drafts(current_user.business_id)},
        step_names=make_steps.STEPS, cost_kinds=make_steps.COST_KINDS, asked_kinds=make_steps.ASKED_KINDS,
        step=step,
        step_costing=make_steps.costing(step["draft"]) if step and step["draft"] and step["draft"].done >= 3 else None,
        step_locked=bool(step and making.used(step["recipe"])),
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
    ref = (request.args.get("make") or "").strip()
    if ref and current_user.has_role(MAKE_ROLE):
        return _step_page(_recipe_of(ref))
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
    draft = {"recipe": ref, "mode": request.form.get("mode") or "new", "product_id": request.form.get("product_id") or "",
             "name": request.form.get("name") or "", "makes": request.form.get("makes") or "",
             "note": request.form.get("note") or "", "lines": [{"product_id": p, "quantity": q} for p, q in _lines()],
             "product_type": request.form.get("product_type") or ""}
    if not draft["note"].strip() and not request.environ.get("cw.bridged"):   # the website asks for a note (the app: not)
        return _page("recipeModal", "Write a note: how it is made, e.g. bake 35 minutes at 200°.", draft, 422)
    ptype = None
    if recipe is None and draft["mode"] != "remake":      # a new product: its type (required; it decides the tax)
        from app.routes.business.stock import types
        ptype, type_error = types.choose(current_user.business.company, draft["product_type"])
        if type_error:
            db.session.rollback()
            return _page("recipeModal", type_error, draft, 422)
    try:
        recipe = making.save_recipe(
            current_user, recipe=recipe, product_id=draft["product_id"] if draft["mode"] == "remake" else None,
            new_name=draft["name"] if draft["mode"] != "remake" else None, makes=_number("makes"), lines=_lines(), note=draft["note"],
            ptype=ptype)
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


def _step_page(recipe, error=None, status=200):
    """The page with the next step of this recipe's run open (make_steps.py): 1 materials … 5 notes."""
    draft = make_steps.draft_of(recipe)
    return _page("makeStep", error, None, status, step={"recipe": recipe, "draft": draft, "error": error})


def _money(name):
    raw = (request.form.get(name) or "").strip()
    return parse(raw, current_user.business.currency) if raw else None


@bp.route("/make/<ref>/<int:step>", methods=["POST"])
@require_role(MAKE_ROLE)
def make_step(ref, step):
    """One step of Make, in order; a finished step is locked. The last one (notes) records the run."""
    _on()
    recipe = _recipe_of(ref)
    draft = make_steps.start(current_user, recipe)
    try:
        if step == 1:
            make_steps.save_materials(draft, batches=_number("batches", 1), lines=_lines())
        elif step == 2:
            kinds, amounts = request.form.getlist("cost_kind"), request.form.getlist("cost_amount")
            costs = []                                   # an empty amount stays None: every cost must get one, 0 if none
            for kind, raw in zip(kinds, amounts):
                costs.append((kind, parse(raw, current_user.business.currency) if (raw or "").strip() else None))
            make_steps.save_costs(draft, costs)
        elif step == 3:
            try:
                occurred_on = date.fromisoformat(request.form.get("occurred_on") or "") if request.form.get("occurred_on") else business_today()
            except ValueError:
                raise making.MakeError("Pick a date.", "occurred_on")
            make_steps.save_results(draft, made=_number("made"), spoiled=_number("spoiled", 0), occurred_on=occurred_on)
        elif step == 4:
            raw = (request.form.get("profit_pct") or "").replace(",", ".").strip()
            try:
                pct = float(raw) if raw else None
            except ValueError:
                raise making.MakeError("The profit is a percentage, e.g. 20.", "profit_pct")
            make_steps.save_price(draft, price=_money("price"), profit_pct=pct)
        elif step == 5:
            run = make_steps.finish(current_user, draft, note=request.form.get("note"))
        else:
            abort(404)
    except (making.MakeError, LocationError, AmountError) as exc:
        db.session.rollback()
        return _step_page(recipe, str(exc), 422)
    if step < 5:
        db.session.commit()
        return redirect(url_for("manufacture.index", make=ref))          # the next step opens
    audit("production_run", f"{run.txn_no} {run.product.sku} +{run.good} ({run.spoiled} spoiled) cost {run.total_cost}"
          f" price {run.product.selling_price}")
    sync_alerts(current_user.business_id)      # materials may now be below their minimum
    db.session.commit()
    flash(f"{run.txn_no}: {run.good:,} {run.product.name} added to stock"
          + (f" ({run.spoiled:,} spoiled)" if run.spoiled else "") + ". They are in Bulk H/W: on the Stock page, press "
          "Move to put them where they belong.", "success")
    return _back("runs")


@bp.route("/make/<ref>/restart", methods=["POST"])
@require_role(MAKE_ROLE)
def make_restart(ref):
    """Throw the run in progress away and start again from step 1 (nothing had moved)."""
    _on()
    recipe = _recipe_of(ref)
    draft = make_steps.draft_of(recipe)
    if draft is not None:
        make_steps.restart(draft)
        audit("production_restarted", recipe.product.sku)
        db.session.commit()
    return redirect(url_for("manufacture.index", make=ref))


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
