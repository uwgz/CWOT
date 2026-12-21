"""Manufacturing: recipes, Make (a production run) and cancelling a run. The caller commits.

Recipe: 1 batch makes 200 Bread — 25 kg Flour, 2 kg Sugar, 1 kg Yeast, 200 bags. Made 200, 8 spoiled, 26 kg Flour
really used, 2,000 of firewood:

    Flour −26 × 800 = 20,800 · Sugar −2 × 1,500 = 3,000 · Yeast −1 × 6,000 = 6,000 · Bags −200 × 20 = 4,000
    inputs 33,800 + other costs 2,000 (Finance, kind "stock") = 35,800 for 192 good loaves → 186 a loaf

The inputs' cost moves into the bread's; profit counts it when the bread sells."""
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.models import Product, ProductionRun, ProductionUse, Recipe, RecipeInput, StockMovement, Transaction
from app.models.mixins import utcnow
from app.routes.business.stock import locations
from app.routes.business.stock.costing import cost_new, recost
from app.utils.tenant import for_business
from app.utils.txno import new_no
from app.utils.money import divide_rounding_half_up, percentage_of   # halves up: 35,800 ÷ 192 = 186

OTHER_COSTS = "Production costs"      # the Finance category of a run's other costs
LABOUR = "Production labour"          # … and of its labour (the people who made it)
MAX_LINES = 30


class MakeError(ValueError):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def enabled(business):
    """Is Manufacturing switched on? It is the company's setting, for all its branches."""
    return bool(business is not None and business.company.manufacturing)


def recipes(business_id):
    """Every recipe of the business (this branch), by the name of what it makes."""
    found = (for_business(Recipe, business_id)
             .options(joinedload(Recipe.product), selectinload(Recipe.inputs).joinedload(RecipeInput.product)).all())
    return sorted(found, key=lambda r: r.product.name.lower())




def reprice(run_ids, depth=0):
    """The inputs of these runs were re-costed: each run's totals and what it made follow. `depth` stops loops."""
    from app.models import ProductionRun

    if depth > 6:
        return
    for run in ProductionRun.query.filter(ProductionRun.id.in_(list(run_ids)), ProductionRun.cancelled_at.is_(None)):
        moves = StockMovement.query.filter(StockMovement.production_id == run.id).all()
        used = {}
        for m in moves:
            if m.kind == "used":
                used[m.product_id] = used.get(m.product_id, 0) + (m.total_cost or 0)
        for u in run.used:
            if u.product_id in used:
                u.cost = used[u.product_id]
        run.inputs_cost = sum(used.values())
        run.total_cost = run.inputs_cost + run.labour_cost + (run.other_cost or 0)
        run.unit_cost = divide_rounding_half_up(run.total_cost, run.good)
        made = [m for m in moves if m.kind == "made"]
        if made and (made[0].total_cost != run.total_cost):
            made[0].total_cost, made[0].unit_cost = run.total_cost, run.unit_cost
            output = db.session.get(Product, run.product_id)
            if output is not None:
                recost(output, _depth=depth + 1)


def batch_cost(recipe):
    """What one batch costs today, at the inputs' average costs."""
    return sum(i.quantity * i.product.average_cost for i in recipe.inputs)


def item_cost(recipe):
    return divide_rounding_half_up(batch_cost(recipe), recipe.makes)


def _clean_lines(business_id, lines, output_id=None):
    """[(product_id, quantity)] → {product: quantity}: own products only, the same input added up, never the product
    made itself."""
    if len(lines) > MAX_LINES:
        raise MakeError(f"At most {MAX_LINES} inputs.", "inputs")
    wanted = {}
    for pid, qty in lines:
        if not str(pid or "").isdigit():
            continue
        if qty is None or qty < 1:
            raise MakeError("Every input needs a quantity of at least 1.", "inputs")
        wanted[int(pid)] = wanted.get(int(pid), 0) + qty
    if output_id is not None and int(output_id) in wanted:
        raise MakeError("A product can't be one of its own inputs.", "inputs")
    if not wanted:
        raise MakeError("Add at least one input, e.g. the flour a batch takes.", "inputs")
    products = {p.id: p for p in for_business(Product, business_id).filter(Product.id.in_(wanted))}
    if len(products) != len(wanted):
        raise MakeError("One of the inputs no longer exists.", "inputs")
    return {products[pid]: qty for pid, qty in wanted.items()}


def save_recipe(user, *, recipe=None, product_id=None, new_name=None, makes, lines, note=None, ptype=None):
    """Add or change a recipe. What it makes is a made product, never a bought one: a new one (new_name, created with
    nothing in stock, marked made) or one made before (product_id: Remake a product). Its materials come from the
    stock list. Returns the recipe."""
    from app.routes.business.stock.services import StockError, create_product

    bid = user.business_id
    if not makes or makes < 1:
        raise MakeError("How many does one batch make? At least 1.", "makes")
    if recipe is not None:
        if used(recipe):
            raise MakeError("This recipe was used to make something, so it is locked. Make uses it as it is.", "name")
        product = recipe.product
    elif (new_name or "").strip():
        try:
            product = create_product(bid, new_name, makes, 0, made=True, ptype=ptype)   # its type: its tax
        except StockError as exc:
            raise MakeError(str(exc), "name") from exc
    else:
        product = for_business(Product, bid).filter(Product.id == int(product_id), Product.made.is_(True)).first() \
            if str(product_id or "").isdigit() else None
        if product is None:
            raise MakeError("Type the name of what it makes, or pick one under Remake a product.", "name")
    inputs = _clean_lines(bid, lines, product.id)
    if recipe is None:
        recipe = for_business(Recipe, bid).filter(Recipe.product_id == product.id).first()
        if recipe is not None and used(recipe):
            raise MakeError(f"{product.name} already has a recipe that was used, so it is locked.", "name")
    if recipe is None:
        recipe = Recipe(business_id=bid, product_id=product.id, product=product)
        db.session.add(recipe)
    recipe.makes, recipe.note = makes, (note or "").strip()[:200] or None
    recipe.inputs.clear()
    db.session.flush()
    for p, qty in inputs.items():
        recipe.inputs.append(RecipeInput(business_id=bid, product_id=p.id, product=p, quantity=qty))
    db.session.flush()
    return recipe


def used(recipe):
    """A recipe that made something (a run not cancelled) is locked: it can't change, and Make takes its materials as
    they are (make_steps.py)."""
    twins = [recipe.product_id] + [pid for (pid,) in for_business(Product, recipe.business_id)
                                   .filter(Product.copy_of_id == recipe.product_id).with_entities(Product.id)]
    return for_business(ProductionRun, recipe.business_id).filter(ProductionRun.product_id.in_(twins),
                                                                    ProductionRun.cancelled_at.is_(None)).count() > 0


def delete_recipe(recipe):
    """The recipe only: the product and the runs already made stay."""
    db.session.delete(recipe)


def _locked(business_id, ids):
    """The products, locked so two people making at once can't overwrite each other's quantity (PostgreSQL)."""
    rows = (for_business(Product, business_id).filter(Product.id.in_(list(ids))).order_by(Product.id)
            .with_for_update().populate_existing().all())      # (the quantities as they are now, not as first read)
    return {p.id: p for p in rows}


def make(user, recipe, *, batches, lines, made, spoiled=0, labour_cost=0, other_cost=0, other_note=None, occurred_on,
         note=None, output=None):
    """A production run: lines = [(product_id, quantity really used)] (the pop-up fills them from the recipe ×
    batches; they can be changed to what was really used). Returns the run."""
    bid = user.business_id
    if not batches or batches < 1:
        raise MakeError("At least 1 batch.", "batches")
    if not made or made < 1:
        raise MakeError("How many came out? At least 1.", "made")
    spoiled = spoiled or 0
    if spoiled < 0 or spoiled >= made:
        raise MakeError(f"Spoiled must be less than the {made:,} made: at least one must be good.", "spoiled")
    other_cost, labour_cost = other_cost or 0, labour_cost or 0
    if other_cost < 0:
        raise MakeError("Other costs can't be negative.", "other_cost")
    if labour_cost < 0:
        raise MakeError("Labour can't be negative.", "labour_cost")

    output = output or recipe.product            # (or its twin at another price: make_steps.output_for)
    used = _clean_lines(bid, lines, output.id)
    products = _locked(bid, [p.id for p in used] + [output.id])
    used = {products[p.id]: qty for p, qty in used.items()}
    output = products[output.id]
    short = [f"{p.name}: {p.quantity:,} in stock, {qty:,} needed" for p, qty in used.items() if p.quantity < qty]
    if short:
        raise MakeError("Not enough in stock. " + " · ".join(short) + ". Buy more first, or make fewer.", "inputs")

    planned = {i.product_id: i.quantity * batches for i in recipe.inputs}
    run = ProductionRun(business_id=bid, txn_no=new_no(bid, "production"), product_id=output.id, product=output,
                        batches=batches, made=made, spoiled=spoiled, labour_cost=labour_cost, other_cost=other_cost,
                        other_note=(other_note or "").strip()[:120] or None, occurred_on=occurred_on,
                        note=(note or "").strip()[:200] or None, user_id=user.id)
    db.session.add(run)
    db.session.flush()

    inputs_cost = 0
    for p, qty in used.items():
        moves = []
        for location, n in locations.take(p, qty):
            m = StockMovement(business_id=bid, product_id=p.id, kind="used", quantity=-n, occurred_on=occurred_on,
                              txn_no=run.txn_no, production_id=run.id, note=f"Used in {run.txn_no}",
                              user_id=user.id, location_id=location.id)
            db.session.add(m)
            moves.append(m)
        p.quantity -= qty
        db.session.flush()
        cost_new(p, moves)                      # each at the input's average cost (costing.py)
        cost = sum(m.total_cost for m in moves)
        inputs_cost += cost
        run.used.append(ProductionUse(business_id=bid, product_id=p.id, product=p, planned=planned.get(p.id, 0),
                                      quantity=qty, cost=cost))
    for pid, qty in planned.items():            # in the recipe but not used this time: kept for the report
        if pid not in {p.id for p in used}:
            run.used.append(ProductionUse(business_id=bid, product_id=pid, planned=qty, quantity=0, cost=0))

    good = made - spoiled
    run.inputs_cost = inputs_cost
    run.total_cost = inputs_cost + labour_cost + other_cost
    run.unit_cost = divide_rounding_half_up(run.total_cost, good)

    hallway = locations.bulk(bid)
    locations.sync(output)
    locations.put(output, hallway, good)
    output.quantity += good
    out = StockMovement(business_id=bid, product_id=output.id, kind="made", quantity=good, unit_cost=run.unit_cost,
                        total_cost=run.total_cost, occurred_on=occurred_on, txn_no=run.txn_no, production_id=run.id,
                        note=f"Made in {run.txn_no}" + (f" — {spoiled:,} spoiled" if spoiled else ""),
                        user_id=user.id, location_id=hallway.id)
    db.session.add(out)
    db.session.flush()
    cost_new(output, [out])
    output.unit_cost = run.unit_cost            # the Cost on the Stock page: the latest run's (like a purchase's)

    if labour_cost:                             # paid out, and part of what each one costs (like a purchase: kind stock)
        db.session.add(Transaction(
            business_id=bid, kind="stock", category=LABOUR, amount=labour_cost, occurred_on=occurred_on,
            description=f"{output.name} × {good:,} ({run.txn_no})"[:200],
            source="production", source_id=run.id, txn_no=run.txn_no, created_by_id=user.id))
    if other_cost:
        db.session.add(Transaction(
            business_id=bid, kind="stock", category=OTHER_COSTS, amount=other_cost, occurred_on=occurred_on,
            description=(f"{output.name} × {good:,} ({run.txn_no})" + (f" — {run.other_note}" if run.other_note else ""))[:200],
            source="production", source_id=run.id, txn_no=run.txn_no, created_by_id=user.id))
    return run


def cancel(user, run):
    """Administrators undo a run made by mistake: the inputs go back where they were taken from, the items made
    leave stock, the other costs leave Finance. The run stays in the list, marked cancelled."""
    if run.cancelled_at is not None:
        raise MakeError(f"{run.txn_no} was already cancelled.")
    bid = run.business_id
    moves = for_business(StockMovement, bid).filter(StockMovement.production_id == run.id).all()
    products = _locked(bid, {m.product_id for m in moves} | {run.product_id})
    output = products[run.product_id]
    made_moves = [m for m in moves if m.kind == "made"]
    good = sum(m.quantity for m in made_moves)
    if output.quantity < good:
        raise MakeError(f"Only {output.quantity:,} {output.name} are left (the others were sold or used), so "
                        f"{run.txn_no} can't be cancelled.")
    hallway = locations.bulk(bid)
    if good:
        locations.take(output, good, first=hallway)
        output.quantity -= good
    for m in moves:
        p = products[m.product_id]
        if m.kind == "used":
            locations.sync(p)
            back = m.location if m.location is not None else hallway
            locations.put(p, back, -m.quantity)
            p.quantity += -m.quantity
        db.session.delete(m)
    db.session.flush()
    for p in products.values():
        recost(p)
    latest = (for_business(StockMovement, bid).filter(StockMovement.product_id == output.id, StockMovement.quantity > 0)
              .order_by(StockMovement.occurred_on.desc(), StockMovement.id.desc()).first())
    if latest is not None:
        output.unit_cost = latest.unit_cost
    for tx in for_business(Transaction, bid).filter_by(source="production", source_id=run.id):
        db.session.delete(tx)
    run.cancelled_at, run.cancelled_by_id = utcnow(), user.id
    return run


def delete_run(run):
    """Administrators remove a cancelled run from the list for good. Cancelling already undid everything it did
    (stock, costs, Finance), so nothing else changes; its number (MK-…) is never given to another run."""
    if run.cancelled_at is None:
        raise MakeError(f"Cancel {run.txn_no} first: only a cancelled run can be deleted.")
    if for_business(StockMovement, run.business_id).filter(StockMovement.production_id == run.id).count():
        raise MakeError(f"{run.txn_no} still has stock movements, so it can't be deleted.")
    db.session.delete(run)                       # (its inputs list goes with it)


def runs(business_id, start=None, end=None, limit=None):
    q = for_business(ProductionRun, business_id).options(
        joinedload(ProductionRun.product), joinedload(ProductionRun.user),
        selectinload(ProductionRun.used).joinedload(ProductionUse.product))
    if start:
        q = q.filter(ProductionRun.occurred_on >= start)
    if end:
        q = q.filter(ProductionRun.occurred_on < end)
    q = q.order_by(ProductionRun.occurred_on.desc(), ProductionRun.id.desc())
    return q.limit(limit).all() if limit else q.all()


def summary(business_id, start=None, end=None):
    """The Production report: per product made (runs, made, spoiled, cost per good item vs its price) and per input
    (planned by the recipes vs really used). Cancelled runs are left out."""
    done = [r for r in runs(business_id, start, end) if r.cancelled_at is None]
    per_product, per_input = {}, {}
    for r in done:
        row = per_product.setdefault(r.product_id, {"product": r.product, "runs": 0, "made": 0, "spoiled": 0, "cost": 0})
        row["runs"] += 1
        row["made"] += r.made
        row["spoiled"] += r.spoiled
        row["cost"] += r.total_cost
        for u in r.used:
            if u.product is None:
                continue
            i = per_input.setdefault(u.product_id, {"product": u.product, "planned": 0, "used": 0, "cost": 0})
            i["planned"] += u.planned
            i["used"] += u.quantity
            i["cost"] += u.cost
    products = []
    for row in per_product.values():
        good = row["made"] - row["spoiled"]
        row["good"] = good
        row["unit_cost"] = divide_rounding_half_up(row["cost"], good)
        price = row["product"].selling_price
        # in whole %, and spoiled in % to one decimal, halves up (the website and the Windows app show these)
        row["margin"] = percentage_of(price - row["unit_cost"], price, places=0)
        row["spoiled_pct"] = percentage_of(row["spoiled"], row["made"]) or 0
        products.append(row)
    products.sort(key=lambda r: -r["cost"])
    inputs = []
    for i in per_input.values():
        i["extra"] = i["used"] - i["planned"]
        i["extra_pct"] = percentage_of(i["extra"], i["planned"])        # to one decimal, halves up
        inputs.append(i)
    inputs.sort(key=lambda i: -i["cost"])
    totals = {"runs": len(done), "made": sum(r.made for r in done), "spoiled": sum(r.spoiled for r in done),
              "cost": sum(r.total_cost for r in done), "labour": sum(r.labour_cost for r in done),
              "other": sum(r.other_cost for r in done)}
    return {"products": products, "inputs": inputs, "totals": totals}
