"""The Stock page, worked out once for the website and the desktop app. Amounts in the smallest unit."""
from sqlalchemy import func
from sqlalchemy.orm import contains_eager, joinedload, selectinload

from app.extensions import db
from app.models import Product, ProductLocation, Role, StockMovement
from app.utils.search import clean_search_text
from app.routes.business.stock import locations
from app.routes.business.stock.services import products_with_history
from app.utils.periods import day_period, day_range
from app.utils.tenant import scoped

PURCHASES_LISTED = 100
LOCATIONS_SHOWN = 10            # on the Locations card; the search box finds the others
LOCATION_SEARCH_LIMIT = 60
RECENT_MOVEMENTS = 100      # 10 shown, Show 10 more for the rest
DELETE_PRODUCT_ROLE = Role.ADMIN


def purchase_seen():
    """An administrator has marked the purchase seen (StockMovement rows; negate it for the unseen ones)."""
    from app.models import SeenMark

    return (db.session.query(SeenMark.id).filter(SeenMark.business_id == StockMovement.business_id,
                                                  SeenMark.kind == "purchase", SeenMark.record_id == StockMovement.id)
            .exists())


class StockPage:
    """The Stock page for one person: every product with where it is kept, the value of the stock, what is low,
    what is waiting in Bulk H/W, every location, the recent movements and the purchases (searched)."""

    def __init__(self, user, search_text="", period=None, unseen=False, type_id=""):
        self.user = user
        self.business_id = user.business_id
        self.search_text = clean_search_text(search_text)
        # purchases of one product type only ("none": those without a type; "" = all)
        self.type_id = type_id if (type_id == "none" or str(type_id or "").isdigit()) else ""
        # the dates of the purchases and movements listed (today, yesterday, the last 7 … 365 days, or all time; 30 days by default),
        # and, for administrators, only the purchases nobody has marked seen yet
        self.period = day_period(period)
        self.start, self.end, self.period_text = day_range(self.period)
        self.unseen = bool(unseen) and user.has_role(Role.ADMIN)
        # every product with where it is kept, in 2 queries
        everything = (scoped(Product).options(selectinload(Product.places).joinedload(ProductLocation.location))
                      .order_by(Product.name).all())
        changed = locations.sync_business(self.business_id, everything)
        self.locations = locations.location_summary(self.business_id)    # [(location, products, items)]
        if changed or db.session.new or db.session.dirty:
            db.session.commit()                          # (most of the time there is nothing to save)
        self.products = [p for p in everything if p.is_active]

    # ------------------------------------------------------------ figures

    @property
    def stock_value(self):
        """What the stock on hand cost (each product at its average cost)."""
        return sum(p.stock_value for p in self.products)

    @property
    def low_products(self):
        """Products at or under their minimum level."""
        return [p for p in self.products if p.is_low]

    @property
    def last_purchase_date(self):
        """The day of the most recent purchase (its own question: the list may be searched)."""
        return (scoped(StockMovement).filter(StockMovement.kind == "purchase")
                .with_entities(func.max(StockMovement.occurred_on)).scalar())

    # ------------------------------------------------------------ lists

    @property
    def empty_locations(self):
        """How many locations hold nothing (Bulk H/W not counted): Delete empty locations."""
        return sum(1 for loc, _, items in self.locations if not loc.is_bulk and not items)

    @property
    def bulk_location(self):
        """Bulk H/W: where bought stock waits to be put in its place."""
        return next(loc for loc, _, _ in self.locations if loc.is_bulk)

    @property
    def waiting_in_bulk(self):
        """[(product, location, quantity)] still waiting in Bulk H/W."""
        return [(p, loc, n) for p in self.products for loc, n in p.where if loc.is_bulk]

    def locations_matching(self, search_text):
        """(search text cleaned, [(location, products, items)] whose name holds it): Bulk H/W first, then the places
        holding stock, then the empty ones."""
        wanted = " ".join((search_text or "").split())[:LOCATION_SEARCH_LIMIT]
        found = sorted((row for row in self.locations if wanted.lower() in row[0].name.lower()),
                       key=lambda row: (not row[0].is_bulk, row[2] <= 0, row[0].name.lower()))
        return wanted, found

    @property
    def recent_movements(self):
        listing = scoped(StockMovement).join(Product)
        if self.start is not None:
            listing = listing.filter(StockMovement.occurred_on >= self.start, StockMovement.occurred_on < self.end)
        return (listing.options(contains_eager(StockMovement.product), joinedload(StockMovement.user))
                .order_by(StockMovement.created_at.desc()).limit(RECENT_MOVEMENTS).all())

    @property
    def recent_transfers(self):
        return locations.recent_transfers(self.business_id)

    @property
    def close_match(self):
        """The search found nothing exact: the list shows close matches (typos forgiven, utils/search.py)."""
        self.listed_purchases
        return self._close

    @property
    def listed_purchases(self):
        """The newest purchases and opening stock, searched by product, code, notes or number."""
        if not hasattr(self, "_listed_purchases"):
            listing = scoped(StockMovement).join(Product).filter(StockMovement.kind.in_(("purchase", "opening")))
            if self.start is not None:
                listing = listing.filter(StockMovement.occurred_on >= self.start, StockMovement.occurred_on < self.end)
            if self.unseen:
                listing = listing.filter(~purchase_seen())
            if self.type_id:
                listing = listing.filter(Product.type_id.is_(None) if self.type_id == "none"
                                         else Product.type_id == int(self.type_id))
            self._close = False
            if self.search_text:          # every word: the item, its code, notes, number or who recorded it
                from app.models import User
                from app.utils.search import search
                listing = listing.outerjoin(User, User.id == StockMovement.user_id)
            listing = (listing.options(contains_eager(StockMovement.product), joinedload(StockMovement.user),
                                       joinedload(StockMovement.location))
                       .order_by(StockMovement.occurred_on.desc(), StockMovement.id.desc()))
            if self.search_text:          # nothing exact: the same search forgiving typos
                self._listed_purchases, self._close = search(
                    listing, self.search_text, Product.name, Product.sku, StockMovement.note, StockMovement.txn_no,
                    User.full_name, limit=PURCHASES_LISTED)
            else:
                self._listed_purchases = listing.limit(PURCHASES_LISTED).all()
        return self._listed_purchases

    @property
    def unseen_purchases(self):
        """How many purchases (within the dates) nobody has marked seen yet: administrators' Unseen button."""
        if not self.user.has_role(Role.ADMIN):
            return 0
        listing = scoped(StockMovement).filter(StockMovement.kind.in_(("purchase", "opening")), ~purchase_seen())
        if self.start is not None:
            listing = listing.filter(StockMovement.occurred_on >= self.start, StockMovement.occurred_on < self.end)
        return listing.count()

    @property
    def deletable_product_ids(self):
        """Products with no purchases or sales left can be deleted (administrators; nobody else)."""
        if not self.user.has_role(DELETE_PRODUCT_ROLE):
            return set()
        return {p.id for p in self.products} - products_with_history(self.business_id)
