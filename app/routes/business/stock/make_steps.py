"""Make, one step at a time (Manufacture → a recipe's ⋮ → Make). A run is recorded in five small steps, in order:

    1 Materials     what this run really used (from the recipe, × batches); can become the recipe
    2 Extra costs   labour, electricity, fuel, transport, packaging, tax, other: one line each
    3 Results       how many came out, how many spoiled, the day
    4 Selling price what one good item cost, the running costs it carries, the profit wanted → the price
    5 Notes         then Finish

A finished step is locked (ProductionDraft.done): it can't be changed, only the whole run thrown away (Restart) and
started again. Nothing moves until Finish: then making.make() takes the materials out, brings the good items in at
what they really cost, and pays the extra costs out in Finance; the price chosen becomes the product's selling price.
The caller commits."""
from datetime import date

from app.extensions import db
from app.models import ProductionDraft, TaxRate
from app.routes.business.stock import making, pricing
from app.routes.business.stock.making import MakeError
from app.utils.money import divide_rounding_half_up, fmt, round_to_whole_units
from app.utils.tenant import for_business

STEPS = ("Materials", "Extra costs", "Results", "Selling price", "Notes")
COST_KINDS = ("Labour", "Electricity", "Fuel", "Transport", "Packaging", "Tax", "Other")
MAX_COSTS = 12


def drafts(business_id):
    return for_business(ProductionDraft, business_id).all()


def draft_of(recipe):
    return for_business(ProductionDraft, recipe.business_id).filter(ProductionDraft.recipe_id == recipe.id).first()


def start(user, recipe):
    """The run in progress for this recipe, or a new one (step 1 open)."""
    draft = draft_of(recipe)
    if draft is None:
        draft = ProductionDraft(business_id=recipe.business_id, recipe_id=recipe.id, recipe=recipe, user_id=user.id,
                                done=0, batches=1, lines=[[i.product_id, i.quantity] for i in recipe.inputs], costs=[])
        db.session.add(draft)
        db.session.flush()
    return draft


def restart(draft):
    """Throw the run in progress away: nothing had moved."""
    db.session.delete(draft)


def _expect(draft, step):
    if step <= draft.done:
        raise MakeError(f"Step {step} is done and locked. To change it, restart this run.")
    if step != draft.done + 1:
        raise MakeError(f"Finish step {draft.done + 1} first.")


# ---------- 1 Materials ----------
def save_materials(draft, *, batches, lines, as_recipe=False):
    _expect(draft, 1)
    if not batches or batches < 1:
        raise MakeError("How many batches? At least 1.", "batches")
    recipe = draft.recipe
    used = making._clean_lines(draft.business_id, lines, recipe.product_id)
    short = [f"{p.name}: {p.quantity:,} in stock, {qty:,} needed" for p, qty in used.items() if p.quantity < qty]
    if short:
        raise MakeError("Not enough in stock. " + " · ".join(short) + ". Buy more first, or make fewer.", "inputs")
    if as_recipe:                                    # what one batch really takes, from now on
        if any(qty % batches for qty in used.values()):
            raise MakeError(f"To save as the recipe, each quantity must divide by the {batches:,} batches.", "inputs")
        recipe.inputs.clear()
        db.session.flush()
        for p, qty in used.items():
            recipe.inputs.append(making.RecipeInput(business_id=recipe.business_id, product_id=p.id, quantity=qty // batches))
    draft.batches, draft.lines, draft.done = batches, [[p.id, qty] for p, qty in used.items()], 1


# ---------- 2 Extra costs ----------
def save_costs(draft, costs):
    """costs: [(kind, amount in the smallest unit)]; none at all is fine (nothing extra)."""
    _expect(draft, 2)
    rows = [(k, a) for k, a in costs if a]
    if len(rows) > MAX_COSTS:
        raise MakeError(f"At most {MAX_COSTS} extra costs.", "costs")
    for kind, amount in rows:
        if kind not in COST_KINDS:
            raise MakeError("Pick what each cost is, e.g. Labour.", "costs")
        if amount < 0:
            raise MakeError("A cost can't be negative.", "costs")
    draft.costs, draft.done = [[k, int(a)] for k, a in rows], 2


# ---------- 3 Results ----------
def save_results(draft, *, made, spoiled, occurred_on):
    _expect(draft, 3)
    if not made or made < 1:
        raise MakeError("How many came out? At least 1.", "made")
    spoiled = spoiled or 0
    if spoiled < 0 or spoiled >= made:
        raise MakeError(f"Spoiled must be less than the {made:,} made: at least one must be good.", "spoiled")
    if occurred_on > date.today():
        raise MakeError("The date can't be in the future.", "occurred_on")
    draft.made, draft.spoiled, draft.occurred_on, draft.done = made, spoiled, occurred_on, 3


# ---------- 4 Selling price ----------
def costing(draft):
    """What one good item costs, and what a price on it means. All in the smallest unit.

    materials (at today's average cost) + extra costs = the batch; ÷ the good ones = one item (the spoiled ones'
    share is carried by the good ones). Running costs (rent, salaries … of the last 3 months, as a % of what was sold)
    are added to reach break-even; the profit wanted goes on top; VAT, when the product has a rate, on the very top."""
    from app.models import Business, Product

    business = db.session.get(Business, draft.business_id)
    ids = [pid for pid, _ in draft.lines]
    products = {p.id: p for p in for_business(Product, draft.business_id).filter(Product.id.in_(ids))} if ids else {}
    materials = sum(products[pid].average_cost * qty for pid, qty in draft.lines if pid in products)
    extra = {}
    for kind, amount in draft.costs or []:
        extra[kind] = extra.get(kind, 0) + amount
    batch = materials + sum(extra.values())
    good = max((draft.made or 0) - (draft.spoiled or 0), 0)
    each = divide_rounding_half_up(batch, good) if good else 0
    spoil_share = divide_rounding_half_up(batch * (draft.spoiled or 0), (draft.made or 1) * good) if good else 0
    product = draft.recipe.product
    overhead = pricing.expenses_percent(draft.business_id) or 0
    keep = business.price_keep_pct if business.price_keep_pct is not None else pricing.DEFAULT_KEEP
    rate = db.session.get(TaxRate, product.tax_rate_id) if product.tax_rate_id else None
    vat = (rate.rate_bp or 0) / 100 if rate and rate.rate_bp else 0
    breakeven = round_to_whole_units(each * (1 + overhead / 100))
    return {"materials": materials, "extra": extra, "batch": batch, "made": draft.made or 0, "spoiled": draft.spoiled or 0,
            "good": good, "each": each, "spoil_share": spoil_share, "overhead_pct": overhead,
            "breakeven": breakeven, "keep_pct": keep if draft.profit_pct is None else draft.profit_pct, "vat_pct": vat,
            "current": product.selling_price or 0, "currency": business.currency,
            "suggested": suggested_price(each, overhead, keep if draft.profit_pct is None else draft.profit_pct, vat,
                                         business.currency)}


def suggested_price(each, overhead_pct, profit_pct, vat_pct, currency):
    """cost of one × (1 + running costs % + profit %) × (1 + VAT %), rounded up to a tidy price."""
    raw = each * (1 + ((overhead_pct or 0) + (profit_pct or 0)) / 100) * (1 + (vat_pct or 0) / 100)
    return pricing.tidy(round_to_whole_units(raw), currency)


def save_price(draft, *, price, profit_pct):
    _expect(draft, 4)
    if price is None or price <= 0:
        raise MakeError("Set a selling price above 0.", "price")
    if profit_pct is not None and not -100 < profit_pct < 1000:
        raise MakeError("The profit must be between −99% and 999%.", "profit_pct")
    draft.price, draft.profit_pct, draft.done = int(price), profit_pct, 4


# ---------- 5 Notes, then Finish ----------
def finish(user, draft, *, note):
    """The last step: the run is recorded (stock, cost, Finance), the price set; the draft goes. Returns the run."""
    _expect(draft, 5)
    if not (note or "").strip():
        raise MakeError("Write a note about this run, e.g. morning batch, oven 2.", "note")
    labour = sum(a for k, a in draft.costs if k == "Labour")
    others = [(k, a) for k, a in draft.costs if k != "Labour"]
    run = making.make(user, draft.recipe, batches=draft.batches, lines=[(str(p), q) for p, q in draft.lines],
                      made=draft.made, spoiled=draft.spoiled or 0, labour_cost=labour,
                      other_cost=sum(a for _, a in others),
                      other_note=" · ".join(f"{k} {fmt(a, user.business.currency)}" for k, a in others)[:120] or None,
                      occurred_on=draft.occurred_on, note=note)
    product = draft.recipe.product
    if draft.price and draft.price != product.selling_price:
        product.selling_price = draft.price
    db.session.delete(draft)
    return run
