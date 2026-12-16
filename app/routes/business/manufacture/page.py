"""The Manufacture page, worked out once for the website and the desktop app. Amounts in the smallest unit."""
from dataclasses import dataclass

from app.models import Product
from app.routes.business.stock import making
from app.utils.money import percentage_of
from app.utils.periods import day_period, day_range
from app.utils.tenant import scoped

DEFAULT_DAYS = "30"
RUNS_LISTED = 200


@dataclass(frozen=True)
class RecipeCost:
    """What one recipe costs today, at the inputs' average costs, against the product's selling price."""
    batch_cost: int
    item_cost: int
    selling_price: int

    @property
    def kept_percent(self):
        """The share of the price kept after the cost, in whole %, halves up; None when there is no price."""
        return percentage_of(self.selling_price - self.item_cost, self.selling_price, places=0)


class ManufacturePage:
    """The Manufacture page for one period: what was made (runs, made, spoiled, cost), each recipe's cost, what each
    product really cost against its price, the inputs used against the recipes, and every run."""

    def __init__(self, user, days=None):
        self.user = user
        self.business_id = user.business_id
        self.days = day_period(days or DEFAULT_DAYS)
        self.start, self.end, self.period_label = day_range(self.days)
        self.report = making.summary(self.business_id, self.start, self.end)
        self.recipes = making.recipes(self.business_id)
        self.recipe_costs = {r.id: RecipeCost(making.batch_cost(r), making.item_cost(r), r.product.selling_price)
                             for r in self.recipes}

    @property
    def listed_runs(self):
        if not hasattr(self, "_listed_runs"):
            self._listed_runs = making.runs(self.business_id, self.start, self.end, limit=RUNS_LISTED)
        return self._listed_runs

    @property
    def products(self):
        """Every product that can go into a recipe or be made."""
        return scoped(Product).filter_by(is_active=True).order_by(Product.name).all()
