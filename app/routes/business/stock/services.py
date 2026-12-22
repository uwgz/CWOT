"""Stock rules live here (not in routes) so Sales and tests can reuse them. Where stock is kept: locations.py.
The caller commits."""
import secrets

from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from app.extensions import db
from app.models import Product, StockMovement, Transaction
from app.models.business.stock import DEFAULT_MIN_PERCENT, QOP
from app.routes.business.stock import locations
from app.routes.business.stock.costing import cost_new, recost
from app.utils.locks import locked
from app.utils.tenant import for_business
from app.utils import money


class StockError(ValueError):
    pass


def generate_sku(business_id, name):
    """First 4 letters in capitals + 4 random digits, unique in the business: RICE4821."""
    prefix = Product.sku_prefix(name)
    taken = {sku for (sku,) in for_business(Product, business_id).filter(Product.sku.like(prefix + "%")).with_entities(Product.sku)}
    if len(taken) >= 9000:
        raise StockError(f"No SKUs left for products starting with {prefix}.")
    while True:
        sku = f"{prefix}{secrets.randbelow(10000):04d}"
        if sku not in taken:
            return sku


def find_product_by_name(business_id, name, made=False):
    """The bought product of that (full) name (made=True: the made one). A made product and a bought one may share a
    name. A type is part of the name ("Cement Type 1"), so two types of one product are two names."""
    return for_business(Product, business_id).filter(func.lower(Product.name) == name.strip().lower(),
                                                     Product.made.is_(bool(made))).first()


def create_product(business_id, name, quantity, unit_cost, unit=QOP, made=False, ptype=None):
    """New product with defaults: minimum = 25% of the first quantity, selling price suggested from the business's
    pricing (cost + 25% until a price has been set with the calculator; see pricing.py), with the VAT of its product
    type inside (`ptype`: exempt, or the default VAT when the business is registered; stock/types.py)."""
    from app.models import Business
    from app.routes.business.stock.pricing import new_product_price

    name = " ".join(name.split())
    if find_product_by_name(business_id, name, made):
        raise StockError("You already make this product: pick it under Remake a product." if made
                         else "This product already exists — use Refill existing instead.")
    from app.routes.business.stock import types

    company = db.session.get(Business, business_id).company
    product = Product(
        business_id=business_id,
        sku=generate_sku(business_id, name),
        name=name,
        unit=unit,
        made=made,
        quantity=0,
        min_level=max(1, money.divide_rounding_half_up(quantity * DEFAULT_MIN_PERCENT, 100)),
        unit_cost=unit_cost,
        selling_price=new_product_price(db.session.get(Business, business_id), unit_cost, types.vat_bp(company, ptype)),
    )
    types.apply(product, company, ptype)
    try:
        with db.session.begin_nested():         # someone else adding the same name at the same moment
            db.session.add(product)
            db.session.flush()
    except IntegrityError:
        raise StockError(f"{product.name} was just added by someone else. Choose it in the list and buy it as stock "
                         "you already have.") from None
    return product


def buy_stock(user, *, mode, quantity, unit_cost, purchased_on, product_id=None, name=None, notes=None,
              ptype=None):
    """Refill or create a product and record the purchase; it arrives in Bulk H/W (managers are told to move it).
    Returns (product, movement, is_new)."""
    is_new = mode == "new"
    if is_new:
        product = create_product(user.business_id, name, quantity, unit_cost, ptype=ptype)
    else:
        # Lock the row so two people buying at once can't overwrite each other's quantity (PostgreSQL).
        product = for_business(Product, user.business_id).filter(Product.id == int(product_id)).with_for_update().populate_existing().first()
        if product is None:
            raise StockError("That product no longer exists.")
        if product.made:
            raise StockError(f"{product.name} is made here (Manufacture), not bought.")
        locations.sync(product)

    hallway = locations.bulk(user.business_id)
    product.quantity += quantity
    product.unit_cost = unit_cost
    locations.put(product, hallway, quantity)

    movement = StockMovement(
        business_id=user.business_id, product_id=product.id, kind="purchase", quantity=quantity,
        unit_cost=unit_cost, total_cost=quantity * unit_cost, occurred_on=purchased_on,
        note=notes or None, user_id=user.id, location_id=hallway.id,
    )
    db.session.add(movement)
    db.session.flush()
    cost_new(product, [movement])   # the stock's weighted average cost (costing.py)
    _move_reminder(product, movement, hallway)

    description = f"{product.name} × {quantity:,}"[:200]      # the note stays with the purchase in Stock
    db.session.add(Transaction(
        business_id=user.business_id, kind="stock", category="Stock purchases", description=description,
        amount=quantity * unit_cost, occurred_on=purchased_on, source="stock_movement", source_id=movement.id,
        txn_no=movement.txn_no, created_by_id=user.id,
    ))
    from app.routes.business.seen.services import auto_seen   # here to avoid a circular import
    auto_seen(user, "purchase", movement.id)
    return product, movement, is_new


def _move_reminder(product, movement, hallway):
    """Tell the managers that bought stock is waiting in Bulk H/W."""
    from app.models import Role
    from app.routes.business.notifications.services import LINKS, notify, people_with_role

    notify(product.business_id, people_with_role(product.business_id, Role.MANAGER), kind="stock",
           key=f"move:{movement.id}", title=f"Move {movement.quantity:,} {product.name} to its place",
           body=f"Just bought, now in {hallway.name}. On the Stock page, press Move to put them where they belong.",
           link=LINKS["stock"])


def _purchase_tx(movement):
    return for_business(Transaction, movement.business_id).filter_by(source="stock_movement", source_id=movement.id).first()


def _latest_purchase(product, exclude_id=None):
    q = StockMovement.query.filter(StockMovement.product_id == product.id, StockMovement.quantity > 0)
    if exclude_id:
        q = q.filter(StockMovement.id != exclude_id)
    return q.order_by(StockMovement.occurred_on.desc(), StockMovement.id.desc()).first()


def _change_stock(product, change):
    """A corrected purchase: more stock goes to Bulk H/W; less is taken from Bulk H/W first, then fewest first."""
    hallway = locations.bulk(product.business_id)
    locations.sync(product)
    if change > 0:
        locations.put(product, hallway, change)
    elif change < 0:
        locations.take(product, -change, first=hallway)
    product.quantity += change


def _audit_removed(product):
    """Did an audit correction take some of this product out of stock?"""
    return for_business(StockMovement, product.business_id).filter(
        StockMovement.product_id == product.id, StockMovement.kind == "audit", StockMovement.quantity < 0).first() is not None


def update_purchase(user, movement, *, quantity, unit_cost, occurred_on, note):
    """Administrators fix a stock purchase. Stock and the expense change with it.
    Items already sold can't be un-bought: the quantity can't drop below what was sold since."""
    from app.routes.business.stock.returns import has_returns

    ret = has_returns(purchase=movement) if movement.id else None
    if ret is not None:
        raise StockError(f"Part of this purchase was sent back ({ret.txn_no}), so it can no longer be changed or deleted.")
    if movement.kind == "sale":
        raise StockError("Stock that left through an order is changed by editing the order.")
    if movement.kind == "audit":
        raise StockError("An audit correction can't be changed.")
    product = for_business(Product, user.business_id).filter(Product.id == movement.product_id).with_for_update().populate_existing().first()
    change = quantity - movement.quantity
    if product.quantity + change < 0:
        lowest = movement.quantity - product.quantity
        if _audit_removed(product):
            raise StockError(f"Only {product.quantity:,} {product.name} are left (some were sold or removed by an audit "
                             f"correction), so this purchase can't go below {lowest:,}. Undoing the correction on the "
                             "audit's page (Surveys → Audits) gives them back.")
        raise StockError(f"Only {product.quantity:,} {product.name} are left (the rest were sold), "
                         f"so this purchase can't go below {lowest:,}.")
    _change_stock(product, change)
    movement.quantity, movement.unit_cost, movement.total_cost = quantity, unit_cost, quantity * unit_cost
    movement.occurred_on, movement.note = occurred_on, note or None
    db.session.flush()
    latest = _latest_purchase(product)
    if latest is not None and latest.id == movement.id:
        product.unit_cost = unit_cost          # the cost on the Stock page is the latest purchase's cost
    recost(product)                            # sales after this purchase get its corrected cost

    tx = _purchase_tx(movement)
    if tx is not None:
        tx.amount, tx.occurred_on = movement.total_cost, occurred_on
        tx.description = (f"{product.name} × {quantity:,}" + (f" — {note}" if note else ""))[:200]
    return product


def delete_purchase(user, movement):
    """Administrators remove a purchase recorded by mistake: stock goes down, the expense is removed."""
    from app.routes.business.stock.returns import has_returns

    ret = has_returns(purchase=movement) if movement.id else None
    if ret is not None:
        raise StockError(f"Part of this purchase was sent back ({ret.txn_no}), so it can no longer be changed or deleted.")
    if movement.kind == "sale":
        raise StockError("Stock that left through an order is removed by deleting the order.")
    if movement.kind == "audit":
        raise StockError("An audit correction can't be removed.")
    product = for_business(Product, user.business_id).filter(Product.id == movement.product_id).with_for_update().populate_existing().first()
    if product.quantity < movement.quantity:
        if _audit_removed(product):
            raise StockError(f"Only {product.quantity:,} {product.name} left: some were sold or removed by an audit "
                             "correction, so this purchase can't be deleted. To delete it, first undo the correction "
                             "on the audit's page (Surveys → Audits), or edit this purchase's quantity instead.")
        raise StockError(f"Only {product.quantity:,} {product.name} left — the rest were sold, so this purchase can't be deleted. "
                         "Edit its quantity instead.")
    _change_stock(product, -movement.quantity)
    previous = _latest_purchase(product, exclude_id=movement.id)
    if previous is not None:
        product.unit_cost = previous.unit_cost
    tx = _purchase_tx(movement)
    if tx is not None:
        db.session.delete(tx)
    from app.routes.business.seen.services import forget
    forget(movement.business_id, "purchase", movement.id)
    db.session.delete(movement)
    db.session.flush()
    recost(product)
    return product


def products_with_history(business_id):
    """Ids of products that still have a purchase, opening stock or sale. Only the others can be deleted."""
    from app.models import SaleItem

    moved = {pid for (pid,) in for_business(StockMovement, business_id).with_entities(StockMovement.product_id).distinct()}
    sold = {pid for (pid,) in for_business(SaleItem, business_id).filter(SaleItem.product_id.isnot(None))
            .with_entities(SaleItem.product_id).distinct()}
    return moved | sold


def delete_product(user, product):
    """Remove a product with no purchases or sales left (administrators); its places and moves go with it."""
    from app.models import Notification, ProductLocation, StockTransfer

    if locked(product) is None:                # a sale at the same moment finishes first, then this checks again
        return
    if product.id in products_with_history(user.business_id):
        raise StockError(f"{product.name} still has purchases or sales. Delete those first — or keep the product: "
                         "its history stays correct.")
    from app.models import ProductionRun, ProductionUse, Recipe, RecipeInput

    for_business(StockTransfer, user.business_id).filter_by(product_id=product.id).delete(synchronize_session=False)
    # manufacturing: recipes that make or use it, and runs still standing
    for recipe in for_business(Recipe, user.business_id).filter_by(product_id=product.id):
        db.session.delete(recipe)
    for_business(RecipeInput, user.business_id).filter_by(product_id=product.id).delete(synchronize_session=False)
    for_business(ProductionUse, user.business_id).filter_by(product_id=product.id).delete(synchronize_session=False)
    for run in for_business(ProductionRun, user.business_id).filter_by(product_id=product.id):
        db.session.delete(run)
    for_business(ProductLocation, user.business_id).filter_by(product_id=product.id).delete(synchronize_session=False)
    Notification.query.filter(Notification.business_id == user.business_id,
                              Notification.key.like(f"stock:{product.id}:%")).delete(synchronize_session=False)
    db.session.expire(product, ["places"])
    db.session.delete(product)


def look_alike(business_id, name):
    """Buy stock → New product: the bought products whose name looks like this one ("Cemnt 50kg" → Cement 50kg),
    best first, so it is refilled rather than added twice (utils/search.py alike)."""
    from app.utils.search import alike

    if find_product_by_name(business_id, " ".join((name or "").split()), False):
        return []                          # the very same name: refused anyway ("already exists — use Refill")
    products = for_business(Product, business_id).filter(Product.is_active.is_(True), Product.made.is_(False)).all()
    return [p for _score, p in alike(name or "", products)]
