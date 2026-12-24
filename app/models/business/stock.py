import re

from app.extensions import db
from app.utils.blobstore import StoredFile
from app.models.mixins import TenantMixin, TimestampMixin, utcnow
from app.utils.timezones import business_today

DEFAULT_MIN_PERCENT = 25     # new product: minimum level = 25% of the first quantity bought (a setting later)
DEFAULT_MARKUP_PERCENT = 25  # new product: selling price = cost + 25% until it's set on the Stock page
BULK_LOCATION = "Bulk H/W"   # where bought stock arrives, until someone moves it to its place
# Every product counts in QoP, quantity of preference: whatever one of it is to the business (a piece, a bag …).
QOP = "QoP"


class Product(TenantMixin, TimestampMixin, db.Model):
    """An item the business keeps in stock. quantity always equals the sum of its movements."""

    __tablename__ = "products"
    __table_args__ = (
        # a made product may have a bought one's name (Manufacture): they stay two products, "Made" shown on the made one
        db.UniqueConstraint("business_id", "name", "made", name="uq_products_business_name"),
        db.UniqueConstraint("business_id", "sku", name="uq_products_business_sku"),
    )

    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(8), nullable=False)          # e.g. RICE4821
    name = db.Column(db.String(120), nullable=False)
    unit = db.Column(db.String(20), nullable=False, default=QOP)    # always QoP (quantity of preference)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    min_level = db.Column(db.Integer, nullable=False, default=0)
    unit_cost = db.Column(db.BigInteger, nullable=False, default=0)    # cost per item in the latest purchase
    selling_price = db.Column(db.BigInteger, nullable=False, default=0)
    stock_cost = db.Column(db.BigInteger, nullable=False, default=0)   # weighted average cost of what's in stock (costing.py)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    made = db.Column(db.Boolean, nullable=False, default=False)   # made here (a recipe's product): never bought
    # its type (Cement Type 1, Cement Type 2): set by an administrator in Rename item; may be empty. It is part of the
    # name ("name" = base name + " " + type), so it shows wherever the product does; Stock and Purchases show it in blue
    variant = db.Column(db.String(60))
    # a made product's twin at another selling price ("Bread [D]", its own SKU): the same recipe, made later
    copy_of_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="SET NULL"), index=True)
    # What it is, in words: the names it goes by in other regions or languages (Purchases › ⋮ › Description)
    description = db.Column(db.Text)
    # The tax it is sold with (Settings → Receipts and tax); empty = the business's default rate
    tax_rate_id = db.Column(db.Integer, db.ForeignKey("tax_rates.id", ondelete="SET NULL"))
    # what kind of product it is (Settings → Receipts and tax): it decides the tax (exempt or the default VAT)
    type_id = db.Column(db.Integer, db.ForeignKey("product_types.id", ondelete="SET NULL"), index=True)
    type = db.relationship("ProductType")       # (not lazy="joined": rows locked FOR UPDATE can't have an outer join)
    # How many days the supplier takes to deliver it (AI suggests: reorder points). Empty: 7 days is assumed.
    lead_days = db.Column(db.Integer)

    movements = db.relationship("StockMovement", back_populates="product", lazy="dynamic", cascade="all, delete-orphan")
    places = db.relationship("ProductLocation", back_populates="product", cascade="all, delete-orphan")
    photos = db.relationship("ProductPhoto", back_populates="product", cascade="all, delete-orphan",
                             order_by="ProductPhoto.id")

    @staticmethod
    def sku_prefix(name):
        """First 4 letters of the name in capitals ('Rice 50kg' -> 'RICE', 'Oil' -> 'OILX')."""
        letters = re.sub(r"[^A-Za-z]", "", name or "").upper()
        return (letters[:4] or "ITEM").ljust(4, "X")

    @property
    def base_name(self):
        """The name without its type ("Cement" of "Cement Type 1")."""
        if self.variant and (self.name or "").endswith(" " + self.variant):
            return self.name[: -len(self.variant) - 1]
        return self.name

    @staticmethod
    def join_name(base, variant):
        """The full name: "Cement" + "Type 1" = "Cement Type 1"."""
        return f"{base} {variant}" if variant else base

    @property
    def ref(self):
        """In page addresses: the SKU (/stock/RICE4821/price)."""
        return self.sku

    @property
    def is_low(self):
        return self.quantity < self.min_level

    @property
    def stock_value(self):
        """What the items in stock cost you: their weighted average cost (costing.py), all together."""
        return self.stock_cost

    @property
    def average_cost(self):
        """Weighted average cost of one item now in stock (unit_cost is the latest purchase's)."""
        if self.quantity <= 0:
            return self.unit_cost
        from app.utils.money import divide_rounding_half_up

        return divide_rounding_half_up(self.stock_value, self.quantity)             # halves up, in whole units (app/utils/money.py)

    @property
    def where(self):
        """[(location, quantity)] with stock, fewest first — the order a sale takes them in."""
        return sorted(((pl.location, pl.quantity) for pl in self.places if pl.quantity > 0),
                      key=lambda x: (x[1], x[0].name.lower()))


class StockMovement(TenantMixin, db.Model):
    """Every change to stock: opening balance, purchase or sale (quantity is + or -)."""

    __tablename__ = "stock_movements"
    # speed: a product's history in date order (costing.py) and a business's sales costs by date (profit)
    __table_args__ = (db.Index("ix_stock_movements_product_date", "product_id", "occurred_on", "id"),
                      db.Index("ix_stock_movements_business_kind_date", "business_id", "kind", "occurred_on"))

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)  # opening | purchase | sale | audit | used | made (production)
    txn_no = db.Column(db.String(12), index=True)   # transaction number, e.g. P-INV-31 (purchases and opening stock) (app/utils/txno.py)
    quantity = db.Column(db.Integer, nullable=False)
    unit_cost = db.Column(db.BigInteger, nullable=False, default=0)
    total_cost = db.Column(db.BigInteger, nullable=False, default=0)   # purchase: as entered · sale: average cost (costing.py)
    occurred_on = db.Column(db.Date, nullable=False, default=lambda: business_today())
    note = db.Column(db.String(255))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    # Where the stock arrived (purchase: Bulk H/W) or was taken from (sale: one movement per location)
    location_id = db.Column(db.Integer, db.ForeignKey("locations.id", ondelete="SET NULL"))
    # Manufacturing: the production run that used (kind "used") or made (kind "made") this stock
    production_id = db.Column(db.Integer, db.ForeignKey("production_runs.id", ondelete="SET NULL"), index=True)

    product = db.relationship("Product", back_populates="movements")
    user = db.relationship("User")
    location = db.relationship("Location")


class Location(TenantMixin, TimestampMixin, db.Model):
    """A place where stock is kept, named by the business: "Shelf A", "Back store", "Fridge 2" …
    Every business has Bulk H/W (is_bulk), where bought stock arrives."""

    __tablename__ = "locations"
    __table_args__ = (db.UniqueConstraint("business_id", "name", name="uq_locations_business_name"),)

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), nullable=False)
    is_bulk = db.Column(db.Boolean, nullable=False, default=False)

    places = db.relationship("ProductLocation", back_populates="location", cascade="all, delete-orphan")


SHELF_SIZES = ("low", "normal", "tall", "very_tall")     # how tall a level is drawn (3D view); normal unless set


class ShelfLevel(TenantMixin, db.Model):
    """How tall one level of a shelf is drawn in the 3D view, for products of different sizes: set only by an
    uploaded list's "heights" part. Only levels set to something other than normal are kept."""

    __tablename__ = "shelf_levels"
    __table_args__ = (db.UniqueConstraint("business_id", "unit", "level", name="uq_shelf_levels_unit_level"),)

    id = db.Column(db.Integer, primary_key=True)
    unit = db.Column(db.String(2), nullable=False)
    level = db.Column(db.Integer, nullable=False)
    size = db.Column(db.String(10), nullable=False)


class ShelfName(TenantMixin, db.Model):
    """What a shelf is called in the 3D view ("Entrance Hall Shelf" for shelf A), set only by an uploaded list's
    "shelves" part. Its places keep their SH:A-… names; a shelf without one is shown as "Shelf A"."""

    __tablename__ = "shelf_names"
    __table_args__ = (db.UniqueConstraint("business_id", "unit", name="uq_shelf_names_unit"),)

    id = db.Column(db.Integer, primary_key=True)
    unit = db.Column(db.String(2), nullable=False)
    name = db.Column(db.String(40), nullable=False)


class ProductLocation(TenantMixin, db.Model):
    """How many of a product are in a location. A product can be in many locations, a location holds many
    products. The quantities of a product always add up to Product.quantity."""

    __tablename__ = "product_locations"
    __table_args__ = (db.UniqueConstraint("product_id", "location_id", name="uq_product_locations_product_location"),)

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id = db.Column(db.Integer, db.ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False, default=0)

    product = db.relationship("Product", back_populates="places")
    location = db.relationship("Location", back_populates="places", lazy="joined")   # (in the same question)


class StockTransfer(TenantMixin, db.Model):
    """Stock moved from one location to another (the total doesn't change). Names are kept, so the history
    still reads right after a location is renamed or removed."""

    __tablename__ = "stock_transfers"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False)
    from_name = db.Column(db.String(60), nullable=False)
    to_name = db.Column(db.String(60), nullable=False)
    refill = db.Column(db.Boolean, nullable=False, default=False)     # the destination already had this product
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    product = db.relationship("Product")
    user = db.relationship("User")


PRODUCT_PHOTOS = 4                                      # at most, per product


class ProductPhoto(TenantMixin, db.Model):
    """A picture of a product, so people can tell similar products apart (Stock → Purchases → the camera icon).
    Up to PRODUCT_PHOTOS per product; made small (app/utils/images.py) and kept in Vercel Blob."""

    __tablename__ = "product_photos"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    code = db.Column(db.String(16), nullable=False, unique=True)     # in the photo's address; random
    size = db.Column(db.Integer, nullable=False, default=0)
    data = db.deferred(db.Column(StoredFile("products", "image/jpeg"), nullable=False))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    product = db.relationship("Product", back_populates="photos")

