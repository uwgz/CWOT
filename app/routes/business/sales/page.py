"""The Sales page, worked out once for the website and the desktop app. Amounts in the smallest unit."""
from datetime import timedelta

from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Partner, Product, Role, Sale, SaleItem, SeenMark
from app.routes.business.sales.services import pending_sales, sales_figures
from app.utils.money import percentage_of
from app.utils.periods import day_period, day_range
from app.utils.search import clean_search_text
from app.utils.tenant import scoped
from app.utils.timezones import business_today

SALES_LISTED = 100              # the newest sales on the list
CUSTOMER_SUGGESTIONS = 200      # names offered when typing a customer
PRICE_FILTERS = ("under", "over")
# the chips above the list: deliveries not delivered yet, delivered, and orders still to be paid
STEP_FILTERS = ("open", "delivered", "unpaid")


def has_line_sold_off_price(how):
    """Sales with a line sold below ("under") or above ("over") the product's selling price at the time."""
    off_price = SaleItem.unit_price < SaleItem.list_price if how == "under" else SaleItem.unit_price > SaleItem.list_price
    return db.session.query(SaleItem.id).filter(SaleItem.sale_id == Sale.id, off_price).exists()


def not_seen_yet():
    """An administrator has marked the order seen (Sale rows; negate it for the unseen ones)."""
    return (db.session.query(SeenMark.id).filter(SeenMark.business_id == Sale.business_id, SeenMark.kind == "sale",
                                                  SeenMark.record_id == Sale.id).exists())


class SalesPage:
    """The list (searched; administrators: filtered by price), this month against the same days of last month,
    today, the average order and top customers and products, after returns."""

    def __init__(self, user, search_text="", price_filter=None, today=None, step_filter=None, period=None, unseen=False):
        self.user = user
        self.business_id = user.business_id
        self.today = today or business_today()
        self.is_admin = user.has_role(Role.ADMIN)
        self.search_text = clean_search_text(search_text)
        # sold below or above the set prices: administrators only
        self.price_filter = price_filter if self.is_admin and price_filter in PRICE_FILTERS else None
        self.step_filter = step_filter if step_filter in STEP_FILTERS else None
        # the list's dates (today, yesterday, the last 7 … 365 days, or all time; 30 days by default) and, for administrators, only the
        # orders nobody has marked seen yet
        self.period = day_period(period)
        self.start, self.end, self.period_text = day_range(self.period, self.today)
        self.unseen = bool(unseen) and self.is_admin
        figures = sales_figures(self.business_id, self.today)
        self.month_total = figures["month_total"]
        self.month_orders = figures["month_orders"]
        self.last_month_same_days_total = figures["last_total"]
        self.today_total = figures["today_total"]
        self.today_orders = figures["today_orders"]
        self.average_sale = figures["average"]
        self.top_customers = figures["top_customers"]
        self.top_products = figures["top_products"]
        self.compared_days_start = figures["same_start"]
        self.compared_days_end = figures["same_end"]          # the day after the last one compared

    # ------------------------------------------------------------ the month against last month

    @property
    def change_percent(self):
        """This month so far against the same days of last month, in % to one decimal; None with nothing to compare."""
        return percentage_of(self.month_total - self.last_month_same_days_total, self.last_month_same_days_total)

    @property
    def compared_days_label(self):
        """'Nov 1–7': the days of last month this month is compared with."""
        last_day = self.compared_days_end - timedelta(days=1)
        return f"{self.compared_days_start:%b} {self.compared_days_start.day}–{last_day.day}"

    @property
    def month_label(self):
        return f"{self.today:%B %Y}"

    # ------------------------------------------------------------ the lists

    @property
    def close_match(self):
        """The search found nothing exact: the list shows close matches (typos forgiven, utils/search.py)."""
        self.listed_sales
        return self._close

    @property
    def listed_sales(self):
        """The newest sales, searched by customer, notes or number, and filtered by price for administrators."""
        if not hasattr(self, "_listed_sales"):
            listing = scoped(Sale)
            if self.start is not None:
                listing = listing.filter(Sale.sold_on >= self.start, Sale.sold_on < self.end)
            if self.unseen:
                listing = listing.filter(~not_seen_yet())
            if self.price_filter == "under":
                listing = listing.filter(has_line_sold_off_price("under"))
            elif self.price_filter == "over":
                listing = listing.filter(has_line_sold_off_price("over") & ~has_line_sold_off_price("under"))
            if self.step_filter == "open":
                listing = listing.filter(Sale.status.isnot(None), Sale.status != "delivered")
            elif self.step_filter == "delivered":
                listing = listing.filter(Sale.status == "delivered")
            elif self.step_filter == "unpaid":
                listing = listing.filter(Sale.paid_amount < Sale.total)
            def listed(q):
                return (q.options(joinedload(Sale.created_by), joinedload(Sale.partner))
                        .order_by(Sale.number.desc()).limit(SALES_LISTED).all())

            self._close = False
            if self.search_text:          # every word: in the customer, notes, number, address or an item sold
                from app.models import SaleItem
                from app.utils.search import matching, trigrams_ready, words

                def found(close):
                    q = listing
                    for w in words(self.search_text):
                        q = q.filter(Sale.partner.has(matching(w, Partner.name, close=close))
                                     | matching(w, Sale.customer_name, Sale.notes, Sale.txn_no, Sale.deliver_to, close=close)
                                     | Sale.items.any(matching(w, SaleItem.product_name, close=close)))
                    return q

                rows = listed(found(False))
                if not rows and trigrams_ready() and any(len(w) >= 4 for w in words(self.search_text)):
                    rows, self._close = listed(found(True)), True       # nothing exact: forgive typos
                self._listed_sales = rows
            else:
                self._listed_sales = listed(listing)
        return self._listed_sales

    @property
    def step_counts(self):
        """{"open": deliveries on their way to being delivered, "unpaid": orders with money still to come}."""
        dated = scoped(Sale)
        if self.start is not None:                     # counted within the dates chosen, like the list
            dated = dated.filter(Sale.sold_on >= self.start, Sale.sold_on < self.end)
        open_ = dated.filter(Sale.status.isnot(None), Sale.status != "delivered").count()
        unpaid = dated.filter(Sale.paid_amount < Sale.total).count()
        unseen = dated.filter(~not_seen_yet()).count() if self.is_admin else 0
        return {"open": open_, "unpaid": unpaid, "unseen": unseen}

    @property
    def products_for_sale(self):
        return scoped(Product).filter_by(is_active=True).order_by(Product.name).all()

    @property
    def customer_names(self):
        return [name for (name,) in scoped(Sale).with_entities(Sale.customer_name).distinct()
                .limit(CUSTOMER_SUGGESTIONS).all()]

    @property
    def sales_waiting_for_payment(self):
        return pending_sales(self.business_id)

