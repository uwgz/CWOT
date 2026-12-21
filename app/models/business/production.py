"""Manufacturing: recipes and production runs (app/routes/business/stock/making.py). A recipe is per batch
("1 batch makes 200 Bread: 25 kg Flour …"), as stock is whole numbers. A run takes the inputs out ("used", at average
cost) and brings the good items in ("made", at the inputs' cost plus other costs ÷ good items), all numbered MK-14."""

from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin, utcnow
from app.utils.timezones import business_today


class Recipe(TenantMixin, TimestampMixin, db.Model):
    """What one batch of a product takes (one recipe per product)."""

    __tablename__ = "recipes"
    __table_args__ = (db.UniqueConstraint("business_id", "product_id", name="uq_recipes_business_product"),)

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    makes = db.Column(db.Integer, nullable=False, default=1)       # one batch makes this many
    note = db.Column(db.String(200))

    product = db.relationship("Product")
    inputs = db.relationship("RecipeInput", back_populates="recipe", cascade="all, delete-orphan",
                             order_by="RecipeInput.id")


class RecipeInput(TenantMixin, db.Model):
    """One input of a recipe: how much of it one batch takes."""

    __tablename__ = "recipe_inputs"

    id = db.Column(db.Integer, primary_key=True)
    recipe_id = db.Column(db.Integer, db.ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False)

    recipe = db.relationship("Recipe", back_populates="inputs")
    product = db.relationship("Product")


class ProductionRun(TenantMixin, db.Model):
    """One press of Make. Cancelled runs are kept (cancelled_at), with their stock given back."""

    __tablename__ = "production_runs"

    id = db.Column(db.Integer, primary_key=True)
    txn_no = db.Column(db.String(12), index=True)                  # MK-14, also on its stock movements
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    batches = db.Column(db.Integer, nullable=False, default=1)
    made = db.Column(db.Integer, nullable=False)                   # everything that came out
    spoiled = db.Column(db.Integer, nullable=False, default=0)     # of which not good to sell
    inputs_cost = db.Column(db.BigInteger, nullable=False, default=0)
    labour_cost = db.Column(db.BigInteger, nullable=False, default=0)  # the people who made it (wages for this run)
    other_cost = db.Column(db.BigInteger, nullable=False, default=0)   # firewood, power…
    other_note = db.Column(db.String(120))
    total_cost = db.Column(db.BigInteger, nullable=False, default=0)
    unit_cost = db.Column(db.BigInteger, nullable=False, default=0)    # per good item
    occurred_on = db.Column(db.Date, nullable=False, default=lambda: business_today())
    note = db.Column(db.String(200))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    cancelled_at = db.Column(db.DateTime(timezone=True))
    cancelled_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))

    product = db.relationship("Product")
    user = db.relationship("User", foreign_keys=[user_id])
    cancelled_by = db.relationship("User", foreign_keys=[cancelled_by_id])
    used = db.relationship("ProductionUse", back_populates="run", cascade="all, delete-orphan", order_by="ProductionUse.id")

    @property
    def good(self):
        return self.made - self.spoiled


class ProductionUse(TenantMixin, db.Model):
    """What a run used of one input: the recipe's amount and what was really used (kept after a cancel, for the
    report)."""

    __tablename__ = "production_uses"

    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(db.Integer, db.ForeignKey("production_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    planned = db.Column(db.Integer, nullable=False, default=0)    # the recipe × batches
    quantity = db.Column(db.Integer, nullable=False)              # really used
    cost = db.Column(db.BigInteger, nullable=False, default=0)    # at the average cost when used

    run = db.relationship("ProductionRun", back_populates="used")
    product = db.relationship("Product")


class ProductionDraft(TenantMixin, TimestampMixin, db.Model):
    """A run being recorded, one step at a time (Manufacture → Make): 1 materials, 2 extra costs, 3 results,
    4 selling price, 5 notes. Steps go in order; a finished one is locked (`done` counts them). Nothing moves until
    the last step: then it becomes a ProductionRun. Restart throws it away. One per recipe."""

    __tablename__ = "production_drafts"
    __table_args__ = (db.UniqueConstraint("business_id", "recipe_id", name="uq_production_drafts_recipe"),)

    STEPS = ("materials", "costs", "results", "price", "notes")

    id = db.Column(db.Integer, primary_key=True)
    recipe_id = db.Column(db.Integer, db.ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    done = db.Column(db.Integer, nullable=False, default=0)          # steps finished (and locked), 0 to 4
    batches = db.Column(db.Integer, nullable=False, default=1)
    lines = db.Column(db.JSON, nullable=False, default=list)         # materials really used: [[product id, quantity]]
    costs = db.Column(db.JSON, nullable=False, default=list)         # extra costs: [[kind, amount (smallest unit)]]
    made = db.Column(db.Integer)
    spoiled = db.Column(db.Integer)
    occurred_on = db.Column(db.Date)
    price = db.Column(db.BigInteger)                                 # the selling price chosen (smallest unit)
    profit_pct = db.Column(db.Float)                                 # … from this profit on top

    recipe = db.relationship("Recipe")
    user = db.relationship("User")
