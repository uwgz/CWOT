"""Stock locations. Bought stock arrives in Bulk H/W until moved; a sale takes from the location with the fewest
first; moving to a location that already has the product refills it. A product's locations always add up to
Product.quantity. The caller commits."""
from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Location, Product, ProductLocation, StockTransfer
from app.models.business.stock import BULK_LOCATION
from app.utils.tenant import for_business


class LocationError(ValueError):
    pass


def clean_name(name):
    return " ".join((name or "").split())[:60]


def bulk(business_id):
    """Bulk H/W: created the first time it's needed."""
    loc = for_business(Location, business_id).filter_by(is_bulk=True).first()
    if loc is None:
        loc = for_business(Location, business_id).filter(func.lower(Location.name) == BULK_LOCATION.lower()).first()
        if loc is None:
            loc = Location(business_id=business_id, name=BULK_LOCATION)
            db.session.add(loc)
        loc.is_bulk = True
        db.session.flush()
    return loc


def all_locations(business_id):
    """Bulk H/W first, then the others by name."""
    q = for_business(Location, business_id).order_by(Location.is_bulk.desc(), func.lower(Location.name))
    found = q.all()
    if found and found[0].is_bulk:
        return found                                        # (nearly always: one database question)
    bulk(business_id)
    return q.all()


def _place(product, location):
    pl = next((p for p in product.places if p.location_id == location.id), None)
    if pl is None:
        pl = ProductLocation(business_id=product.business_id, product_id=product.id, location_id=location.id,
                             quantity=0, location=location)
        product.places.append(pl)
    return pl


def put(product, location, quantity):
    """Add stock to a location (the product's total is changed by the caller)."""
    if quantity > 0:
        _place(product, location).quantity += quantity


def take(product, quantity, first=None):
    """Take stock out of locations, fewest first (or from `first` before the others). Returns [(location, n)].
    Raises LocationError when the locations don't hold enough."""
    sync(product)
    left, taken = quantity, []
    places = sorted((p for p in product.places if p.quantity > 0), key=lambda p: (p.quantity, p.location.name.lower()))
    if first is not None:
        places.sort(key=lambda p: p.location_id != first.id)       # `first` goes to the front, the rest stay in order
    for pl in places:
        if left <= 0:
            break
        n = min(pl.quantity, left)
        pl.quantity -= n
        left -= n
        taken.append((pl.location, n))
    if left > 0:
        raise LocationError(f"Only {quantity - left:,} {product.name} can be found in the locations.")
    return taken


def sync(product):
    """Make the locations add up to the product's total: anything unaccounted for goes to Bulk H/W."""
    held = sum(p.quantity for p in product.places)
    if held < product.quantity:
        put(product, bulk(product.business_id), product.quantity - held)
    elif held > product.quantity:
        extra = held - product.quantity
        for pl in sorted((p for p in product.places if p.quantity > 0), key=lambda p: p.quantity):
            n = min(pl.quantity, extra)
            pl.quantity -= n
            extra -= n
            if not extra:
                break


def sync_business(business_id, products=None):
    """sync() every product of a business that is out of step. `products`: all of them, already loaded with their
    places (the Stock page has them): then no database question at all."""
    if products is not None:
        held = {p.id: sum(pl.quantity for pl in p.places) for p in products}
    else:
        held = dict(db.session.query(ProductLocation.product_id, func.coalesce(func.sum(ProductLocation.quantity), 0))
                    .filter(ProductLocation.business_id == business_id).group_by(ProductLocation.product_id).all())
    changed = 0
    for product in (products if products is not None else for_business(Product, business_id)):
        if held.get(product.id, 0) != product.quantity:
            sync(product)
            changed += 1
    if changed:
        db.session.flush()
    return changed


def describe(taken):
    """[(Shelf A, 10), (Shelf B, 35)] -> 'Shelf A 10, Shelf B 35'."""
    return ", ".join(f"{loc.name} {n:,}" for loc, n in taken)


# ---- managing locations -------------------------------------------------------------------------

def _name_taken(business_id, name, exclude_id=None):
    q = for_business(Location, business_id).filter(func.lower(Location.name) == name.lower())
    if exclude_id:
        q = q.filter(Location.id != exclude_id)
    return q.first() is not None


def create_location(business_id, name):
    name = clean_name(name)
    if not name:
        raise LocationError("Give the location a name, e.g. Shelf A.")
    if _name_taken(business_id, name):
        raise LocationError(f"There is already a location called {name}.")
    loc = Location(business_id=business_id, name=name)
    db.session.add(loc)
    db.session.flush()
    return loc


def rename_location(location, name):
    name = clean_name(name)
    if location.is_bulk:
        raise LocationError(f"{BULK_LOCATION} is where bought stock arrives, so it keeps its name.")
    if not name:
        raise LocationError("Give the location a name.")
    if _name_taken(location.business_id, name, exclude_id=location.id):
        raise LocationError(f"There is already a location called {name}.")
    location.name = name


def delete_location(location):
    if location.is_bulk:
        raise LocationError(f"{BULK_LOCATION} is where bought stock arrives, so it can't be removed.")
    if any(p.quantity > 0 for p in location.places):
        raise LocationError(f"{location.name} still holds stock. Move it to another location first.")
    db.session.delete(location)


# ---- moving stock -------------------------------------------------------------------------------

def move(user, product, source, destination, quantity):
    """Move stock between two locations. Returns the StockTransfer (its .refill says whether the destination
    already had this product)."""
    if source.id == destination.id:
        raise LocationError("Pick two different locations.")
    if quantity < 1:
        raise LocationError("Move at least 1.")
    sync(product)
    have = _place(product, source).quantity
    if quantity > have:
        raise LocationError(f"{source.name} only has {have:,} {product.name}.")
    target = _place(product, destination)
    refill = target.quantity > 0
    _place(product, source).quantity -= quantity
    target.quantity += quantity
    transfer = StockTransfer(business_id=product.business_id, product_id=product.id, quantity=quantity,
                             from_name=source.name, to_name=destination.name, refill=refill, user_id=user.id)
    db.session.add(transfer)
    db.session.flush()
    return transfer


def recent_transfers(business_id, limit=6):
    return (for_business(StockTransfer, business_id).options(joinedload(StockTransfer.user)).order_by(StockTransfer.created_at.desc(), StockTransfer.id.desc())
            .limit(limit).all())


def location_summary(business_id):
    """[(location, products with stock there, total quantity)] for the Locations card."""
    rows = dict((lid, (n, q)) for lid, n, q in db.session.query(
        ProductLocation.location_id, func.count(ProductLocation.id), func.coalesce(func.sum(ProductLocation.quantity), 0))
        .filter(ProductLocation.business_id == business_id, ProductLocation.quantity > 0)
        .group_by(ProductLocation.location_id))
    return [(loc, *rows.get(loc.id, (0, 0))) for loc in all_locations(business_id)]
