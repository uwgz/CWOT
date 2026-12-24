"""Stock locations. Bought stock arrives in Bulk H/W until moved; a sale takes from the location with the fewest
first; moving to a location that already has the product refills it. A product's locations always add up to
Product.quantity. The caller commits."""
import re

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Location, Product, ProductLocation, ShelfLevel, ShelfName, StockTransfer
from app.models.business.stock import BULK_LOCATION, SHELF_SIZES
from app.utils.tenant import for_business


class LocationError(ValueError):
    pass


def clean_name(name):
    return " ".join((name or "").split())[:60]


SHELF_PLACE = re.compile(r"^SH:([A-Z]{1,2})-(\d{1,3})-(\d{1,3})(?:-(\d{1,3}))?$", re.I)


def shelf_place(name):
    """SH:A-02-03 → ("A", 2, 3, 3): shelf A, level 2, place 3. A long product lying across places 1 to 3 has one
    wide place: SH:A-02-01-03 → ("A", 2, 1, 3). None for any other name (Back store, Fridge 2 …)."""
    m = SHELF_PLACE.match((name or "").strip())
    if not m:
        return None
    first = int(m.group(3))
    last = int(m.group(4)) if m.group(4) else first
    if not int(m.group(2)) or not first:
        return None
    return m.group(1).upper(), int(m.group(2)), first, last


def check_shelf_name(name, from_file=False):
    """Wide places (a long product across places 01 to 03: SH:A-02-01-03) come only from an uploaded list, like
    shelf names and level heights: the file is the plan of the shop."""
    place = SHELF_PLACE.match(name)
    if not place or not place.group(4):
        return
    if not from_file:
        raise LocationError(f"{name} is a wide place. Wide places come from a file: Add location → Upload a list.")
    if int(place.group(4)) <= int(place.group(3)):
        raise LocationError(f"{name}: the last place comes after the first, e.g. SH:A-02-01-03 for places 01 to 03.")


def covered(business_id, names):
    """Shelf places the new names lie over, for the warning after adding them: {new name: [places under it]}. The
    stock in those can be moved into the new place, then they can be deleted (Delete keeps nothing hidden)."""
    new = {n: shelf_place(n) for n in names}
    new = {n: p for n, p in new.items() if p}
    if not new:
        return {}
    others = [(loc.name, shelf_place(loc.name)) for loc in for_business(Location, business_id)]
    found = {}
    for name, (shelf, level, first, last) in new.items():
        under = [o for o, p in others if p and o != name and p[0] == shelf and p[1] == level
                 and p[2] <= last and first <= p[3]]
        if under:
            found[name] = sorted(under)
    return found


def bulk(business_id):
    """Bulk H/W: created the first time it's needed."""
    loc = for_business(Location, business_id).filter_by(is_bulk=True).first()
    if loc is None:
        from app.utils import live

        with live.quietly():                 # (made by the app the first time: not a change anyone made)
            loc = for_business(Location, business_id).filter(func.lower(Location.name) == BULK_LOCATION.lower()).first()
            if loc is None:
                loc = Location(business_id=business_id, name=BULK_LOCATION)
                db.session.add(loc)
            loc.is_bulk = True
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
    out_of_step = [p for p in (products if products is not None else for_business(Product, business_id))
                   if held.get(p.id, 0) != p.quantity]
    if out_of_step:
        from app.utils import live

        with live.quietly():                 # bookkeeping of where stock is kept, not a change anyone made
            for product in out_of_step:
                sync(product)
    return len(out_of_step)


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
    check_shelf_name(name)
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
    check_shelf_name(name)
    if _name_taken(location.business_id, name, exclude_id=location.id):
        raise LocationError(f"There is already a location called {name}.")
    location.name = name


def delete_location(location):
    from app.utils.locks import locked
    if locked(location) is None:
        return
    db.session.expire(location, ["places"])          # (what it holds now, not what this request read)
    if location.is_bulk:
        raise LocationError(f"{BULK_LOCATION} is where bought stock arrives, so it can't be removed.")
    if any(p.quantity > 0 for p in location.places):
        raise LocationError(f"{location.name} still holds stock. Move it to another location first.")
    db.session.delete(location)


def delete_empty(business_id):
    """Locations ▸ ≡ ▸ Delete empty locations: every location holding no stock, in one go (Bulk H/W stays).
    Returns the names removed. Moves and stock history keep the names, so nothing is lost."""
    held = {lid for (lid,) in db.session.query(ProductLocation.location_id)
            .filter(ProductLocation.business_id == business_id, ProductLocation.quantity > 0)}
    empty = [loc for loc in for_business(Location, business_id).filter(Location.is_bulk.is_(False))
             .with_for_update() if loc.id not in held]
    for loc in empty:
        db.session.delete(loc)
    return sorted(loc.name for loc in empty)


# ---- moving stock -------------------------------------------------------------------------------

def move(user, product, source, destination, quantity):
    """Move stock between two locations. Returns the StockTransfer (its .refill says whether the destination
    already had this product)."""
    if source.id == destination.id:
        raise LocationError("Pick two different locations.")
    if quantity < 1:
        raise LocationError("Move at least 1.")
    from app.utils.locks import locked
    if locked(product) is None:               # a sale taking from the same place waits, or this does
        raise LocationError("That product was just removed.")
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


def shelf_map(business_id):
    """Stock → ≡ → 3D view: every location with what it holds, and the products to look up. Shelf places are named
    SH:<shelf>-<level>-<place>, e.g. SH:A-02-03 = shelf A, level 2 from the floor, place 3 from the left (made at
    once with SH:A-{01-02}-{01-03}); a long product across places 1 to 3 has one wide place, SH:A-02-01-03. The
    viewer (static/js/shelves3d.js) draws those and lists the others by name."""
    held = {}
    for lid, qty, sku, name in (db.session.query(ProductLocation.location_id, ProductLocation.quantity, Product.sku,
                                                 Product.name)
                                .join(Product, Product.id == ProductLocation.product_id)
                                .filter(ProductLocation.business_id == business_id, ProductLocation.quantity > 0)):
        held.setdefault(lid, []).append([sku, name, qty])
    return {
        "locations": [{"name": loc.name, "bulk": bool(loc.is_bulk), "items": held.get(loc.id, [])}
                      for loc in all_locations(business_id)],
        "products": [[sku, name] for sku, name in for_business(Product, business_id)
                     .with_entities(Product.sku, Product.name).order_by(func.lower(Product.name))],
        "heights": {f"{s.unit}-{s.level}": s.size for s in for_business(ShelfLevel, business_id)},
        "names": {s.unit: s.name for s in for_business(ShelfName, business_id)},
    }


SHELF_NAME_MAX = 40


def set_shelf_name(business_id, unit, name):
    """What shelf A is called in the 3D view. Empty: back to "Shelf A"."""
    unit, name = (unit or "").strip().upper(), " ".join((name or "").split())
    if not re.fullmatch(r"[A-Z]{1,2}", unit):
        raise LocationError("Pick a shelf.")
    if len(name) > SHELF_NAME_MAX:
        raise LocationError(f"Keep the shelf's name under {SHELF_NAME_MAX} characters.")
    row = for_business(ShelfName, business_id).filter_by(unit=unit).with_for_update().first()
    if not name:
        if row:
            db.session.delete(row)
    elif row:
        row.name = name
    else:
        db.session.add(ShelfName(business_id=business_id, unit=unit, name=name))


def set_level_size(business_id, unit, level, size):
    """A level drawn lower or taller (3D view), from an uploaded list. Normal is the default, so it is not kept."""
    unit = (unit or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{1,2}", unit) or not 1 <= level <= 999 or size not in SHELF_SIZES:
        raise LocationError("Pick a shelf, a level and a height.")
    row = for_business(ShelfLevel, business_id).filter_by(unit=unit, level=level).with_for_update().first()
    if size == "normal":
        if row:
            db.session.delete(row)
    elif row:
        row.size = size
    else:
        db.session.add(ShelfLevel(business_id=business_id, unit=unit, level=level, size=size))


def location_summary(business_id):
    """[(location, products with stock there, total quantity)] for the Locations card."""
    rows = dict((lid, (n, q)) for lid, n, q in db.session.query(
        ProductLocation.location_id, func.count(ProductLocation.id), func.coalesce(func.sum(ProductLocation.quantity), 0))
        .filter(ProductLocation.business_id == business_id, ProductLocation.quantity > 0)
        .group_by(ProductLocation.location_id))
    return [(loc, *rows.get(loc.id, (0, 0))) for loc in all_locations(business_id)]


# ---- many at once: a JSON list (Stock → Add location → Upload a list) ---------------------------

MAX_UPLOAD = 1000                 # names in one file (after ranges are filled in)
MAX_FILE_BYTES = 200_000
_RANGE = re.compile(r"\{([0-9]+|[A-Za-z])-([0-9]+|[A-Za-z])\}")
EXAMPLE = {                       # a hardware shop: what a real file could look like
    "locations": [
        "Back store",
        "Fridge 2",
        "SH:A-{01-05}-{01-05}",       # shelf A: 5 levels of 5 places (screws, nails, small boxes)
        "SH:B-{03-05}-{01-04}",       # shelf B: levels 3 to 5, 4 places each (paint tins)
        "SH:B-02-01-02",              # shelf B, level 2: wide places for long items (pipes, rods)
        "SH:B-02-03-04",
        "SH:B-01-01-04",              # shelf B, level 1: one place the whole width (iron sheets)
        "SH:{C-D}-{01-04}-{01-03}",   # shelves C and D: 4 levels of 3 places (cement bags, buckets)
    ],
    "shelves": {                      # optional: what each shelf is called in the 3D view ("Shelf A" when left out)
        "A": "Entrance Hall Shelf",
        "B": "Long Items",
        "C": "Cement",
        "D": "Buckets and Tools",
    },
    "heights": {                      # optional: how tall a level is drawn in the 3D view (normal when left out)
        "A-05": "low",                # shelf A, level 5: small boxes
        "B-01": "very_tall",          # iron sheets stacked high
        "B-02": "tall",               # pipes and rods
        "{C-D}-01": "tall",           # cement bags on the bottom levels of C and D
    },
}


def _expand(text):
    """Fill in ranges: "SH:A-{01-03}-01" → SH:A-01-01, SH:A-02-01, SH:A-03-01. {A-C} counts letters; numbers keep
    their zeros (01–10 → 01, 02 … 10). Stops early when a range would make more than MAX_UPLOAD names."""
    m = _RANGE.search(text)
    if not m:
        return [text]
    a, b = m.group(1), m.group(2)
    if a.isdigit() != b.isdigit():
        raise LocationError(f"“{m.group(0)}” mixes a number and a letter: use {{01-05}} or {{A-E}}.")
    if a.isdigit():
        lo, hi, width = int(a), int(b), len(a) if a.startswith("0") else 1
        values = [str(n).zfill(width) for n in range(min(lo, hi), max(lo, hi) + 1)]
    else:
        lo, hi = sorted((a, b))
        if a.isupper() != b.isupper():
            raise LocationError(f"“{m.group(0)}” mixes capital and small letters.")
        values = [chr(c) for c in range(ord(lo), ord(hi) + 1)]
    if len(values) > MAX_UPLOAD:
        raise LocationError(f"“{m.group(0)}” makes more than {MAX_UPLOAD:,} locations.")
    out = []
    for v in values:
        out += _expand(text[:m.start()] + v + text[m.end():])
        if len(out) > MAX_UPLOAD:
            raise LocationError(f"The file makes more than {MAX_UPLOAD:,} locations: split it into smaller files.")
    return out


def names_from_json(raw):
    return read_upload(raw)[0]


HEIGHT_KEY = re.compile(r"^(?:SH:)?([A-Z]{1,2})-(\d{1,3})$", re.I)


def _heights(given):
    """The optional "heights" part: {"B-01": "tall", "{C-D}-01": "very_tall"} → {("B", 1): "tall", …}."""
    if given is None:
        return {}
    if not isinstance(given, dict):
        raise LocationError('Write the heights as shelf-level and height: "heights": {"B-01": "tall"}.')
    out = {}
    for key, size in given.items():
        size = str(size).strip().lower().replace(" ", "_")
        if size not in SHELF_SIZES:
            raise LocationError(f"“{key}”: the height is one of low, normal, tall or very_tall.")
        for one in _expand(str(key).strip()):
            m = HEIGHT_KEY.match(one)
            if not m or not 1 <= int(m.group(2)) <= 999:
                raise LocationError(f"“{one}” isn't a shelf and level: write it like B-01 (shelf B, level 1).")
            out[(m.group(1).upper(), int(m.group(2)))] = size
    return out


def _shelf_names(given):
    """The optional "shelves" part: {"A": "Entrance Hall Shelf"} → {"A": "Entrance Hall Shelf"}."""
    if given is None:
        return {}
    if not isinstance(given, dict):
        raise LocationError('Write the shelf names as letter and name: "shelves": {"A": "Entrance Hall Shelf"}.')
    out = {}
    for key, name in given.items():
        key = str(key).strip().upper().removeprefix("SH:")
        if not re.fullmatch(r"[A-Z]{1,2}", key) or not isinstance(name, str):
            raise LocationError(f"“{key}”: a shelf is its letter (A, B …) and a name in quotes.")
        if len(" ".join(name.split())) > SHELF_NAME_MAX:
            raise LocationError(f"“{name[:30]}…”: keep a shelf's name under {SHELF_NAME_MAX} characters.")
        out[key] = name
    return out


def set_heights(business_id, heights, names=None):
    for (shelf, level), size in heights.items():
        set_level_size(business_id, shelf, level, size)
    for shelf, name in (names or {}).items():
        set_shelf_name(business_id, shelf, name)


def read_upload(raw):
    """An uploaded JSON file: (location names, level heights, shelf names). Accepted: ["Shelf A", "Shelf B"], {"locations": [...]},
    or items as {"name": "Shelf A"}; each name may hold ranges ({01-05}, {A-E}). Names repeated in the file count
    once. With {"locations": …}, an optional "heights": {"B-01": "tall"} sets how tall levels are drawn and an optional
    "shelves": {"A": "Entrance Hall Shelf"} what the shelves are called (3D view)."""
    import json

    if not raw:
        raise LocationError("Choose a JSON file with your locations.")
    if len(raw) > MAX_FILE_BYTES:
        raise LocationError("That file is too big: keep it under 200 KB.")
    try:
        data = json.loads(raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw)
    except (UnicodeDecodeError, ValueError):
        raise LocationError("That isn't a JSON file we can read. It should look like the example: "
                            '{"locations": ["Shelf A", "SH:A-{01-05}-{01-05}"]}') from None
    heights, shelves = {}, {}
    if isinstance(data, dict):
        heights = _heights(data.get("heights"))
        shelves = _shelf_names(data.get("shelves"))
        data = data.get("locations")
    if not isinstance(data, list) or not data:
        raise LocationError('Put the names in a list: {"locations": ["Shelf A", "Shelf B"]}.')
    names, seen = [], set()
    for item in data:
        if isinstance(item, dict):
            item = item.get("name")
        if not isinstance(item, str):
            raise LocationError("Each location is a name in quotes, e.g. \"Shelf A\".")
        for name in _expand(item):
            name = " ".join(name.split())
            if not name:
                continue
            if len(name) > 60:
                raise LocationError(f"“{name[:40]}…” is longer than 60 characters.")
            check_shelf_name(name, from_file=True)
            if name.lower() not in seen:
                seen.add(name.lower())
                names.append(name)
            if len(names) > MAX_UPLOAD:
                raise LocationError(f"The file makes more than {MAX_UPLOAD:,} locations: split it into smaller files.")
    if not names:
        raise LocationError("The file has no location names.")
    return names, heights, shelves


def create_many(business_id, names):
    """Make the locations not there yet: (created, already there). Names already used (any capitals) are left."""
    taken = {n.lower() for (n,) in for_business(Location, business_id).with_entities(Location.name)}
    taken.add(BULK_LOCATION.lower())
    created, existing = [], []
    for name in names:
        if name.lower() in taken:
            existing.append(name)
            continue
        db.session.add(Location(business_id=business_id, name=name))
        taken.add(name.lower())
        created.append(name)
    db.session.flush()
    return created, existing
