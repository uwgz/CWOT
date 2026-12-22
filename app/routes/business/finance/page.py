"""The Finance page, worked out once for the website (finance/routes.py) and the Windows app (api/pages.py).
Amounts are in the currency's smallest unit."""

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db

from app.models import Role, Transaction
from app.models.business.finance import KINDS as ALL_KINDS
from app.models.business.finance import MONEY_IN_KINDS, MONEY_OUT_KINDS, NO_CASH_KINDS, money_in
from app.models.business.payroll import period_key, period_label
from app.routes.business.finance.capacity import loss_capacity
from app.routes.business.finance.profit import profit_by_product, profit_summary
from app.routes.business.finance.services import fully_paid, salaried_count
from app.utils.search import clean_search_text
from app.utils.periods import day_period, day_range
from app.utils.tenant import scoped
from app.utils.timezones import business_today

KINDS = [("all", "All"), ("sale", "Sales"), ("income", "Other income"), ("expense", "Expenses"), ("stock", "Stock"), ("property", "Property"),
         ("financing", "Owner & loans"), ("refund", "Refunds"), ("salary", "Salaries"), ("depreciation", "Depreciation")]
# each tab's kinds; a second kind is counted with a minus sign (owner & loans: in − out, refunds: given − received)
TAB_KINDS = {"sale": ("sale",), "income": ("income",), "expense": ("expense",), "stock": ("stock",), "property": ("property",),
             "financing": ("fin_in", "fin_out"), "refund": ("refund", "refund_in"), "salary": ("salary",),
             "depreciation": NO_CASH_KINDS}
# All lists money that moved: depreciation entries are on their own tab
TRANSACTIONS_LISTED = 200


def entry_seen():
    """An administrator has marked the entry seen: a sale's, purchase's or salary's entry by the sale, purchase or
    salary itself (seen/services.tx_key), any other entry by itself. Negate it for the unseen ones."""
    from sqlalchemy import and_, case

    from app.models import SeenMark
    from app.routes.business.seen.services import SOURCE_KIND

    linked = [(and_(Transaction.source == source, Transaction.source_id.isnot(None)), kind)
              for source, kind in SOURCE_KIND.items()]
    kind = case(*linked, else_="transaction")
    record = case((and_(Transaction.source.in_(list(SOURCE_KIND)), Transaction.source_id.isnot(None)),
                   Transaction.source_id), else_=Transaction.id)
    return (db.session.query(SeenMark.id).filter(SeenMark.business_id == Transaction.business_id,
                                                  SeenMark.kind == kind, SeenMark.record_id == record).exists())


class FinancePage:
    def __init__(self, user, period=None, kind=None, search_text="", unseen=False):
        self.user = user
        self.business_id = user.business_id
        self.is_admin = user.has_role(Role.ADMIN)     # managers don't see the cash
        self.period = day_period(period)
        self.kind = kind if kind in dict(KINDS) else "all"
        self.search_text = clean_search_text(search_text)
        self.unseen = bool(unseen) and self.is_admin           # administrators: only what nobody has marked seen
        self.start, self.end, self.period_text = day_range(self.period)
        self._in_period = scoped(Transaction)
        if self.start:
            self._in_period = self._in_period.filter(Transaction.occurred_on >= self.start,
                                                     Transaction.occurred_on < self.end)
        self._add_up()

    def _add_up(self):
        """totals {kind: {"amount", "count"}} and money_in / money_out [(category, amount)], largest first."""
        self.totals = {kind: {"amount": 0, "count": 0} for kind in ALL_KINDS}
        self.money_in, self.money_out = [], []
        for kind, category, amount, count in (self._in_period
                                              .with_entities(Transaction.kind, Transaction.category,
                                                             func.sum(Transaction.amount), func.count(Transaction.id))
                                              .group_by(Transaction.kind, Transaction.category)):
            amount = int(amount or 0)
            self.totals[kind]["amount"] += amount
            self.totals[kind]["count"] += count
            if kind not in NO_CASH_KINDS:
                (self.money_in if money_in(kind) else self.money_out).append((category, amount))
        self.money_in.sort(key=lambda row: -row[1])
        self.money_out.sort(key=lambda row: -row[1])

    @property
    def money_in_total(self):
        return sum(self.totals[kind]["amount"] for kind in MONEY_IN_KINDS)

    @property
    def money_out_total(self):
        return sum(self.totals[kind]["amount"] for kind in MONEY_OUT_KINDS)

    @property
    def net_cash_flow(self):
        return self.money_in_total - self.money_out_total

    def tab_total(self, key):
        first, *rest = TAB_KINDS[key]
        return {"amount": self.totals[first]["amount"] - sum(self.totals[k]["amount"] for k in rest),
                "count": sum(self.totals[k]["count"] for k in TAB_KINDS[key])}

    @property
    def count_by_kind(self):
        counts = {key: self.tab_total(key)["count"] for key in TAB_KINDS}
        return {"all": sum(n for key, n in counts.items() if key != "depreciation"), **counts}

    @property
    def close_match(self):
        """The search found nothing exact: the list shows close matches (typos forgiven, utils/search.py)."""
        self.listed_transactions
        return self._close

    @property
    def listed_transactions(self):
        if not hasattr(self, "_listed_transactions"):
            listing = (self._in_period.filter(Transaction.kind.notin_(NO_CASH_KINDS)) if self.kind == "all"
                       else self._in_period.filter(Transaction.kind.in_(TAB_KINDS[self.kind])))
            if self.unseen:
                listing = listing.filter(~entry_seen())
            listing = (listing.options(joinedload(Transaction.created_by))
                       .order_by(Transaction.occurred_on.desc(), Transaction.id.desc()))
            self._close = False
            if self.search_text:          # nothing exact: the same search forgiving typos (utils/search.py)
                from app.utils.search import search
                self._listed_transactions, self._close = search(
                    listing, self.search_text, Transaction.description, Transaction.party, Transaction.category,
                    Transaction.txn_no, limit=TRANSACTIONS_LISTED)
            else:
                self._listed_transactions = listing.limit(TRANSACTIONS_LISTED).all()
        return self._listed_transactions

    @property
    def unseen_count(self):
        """Entries in the dates (money that moved) nobody has marked seen: administrators' Unseen button."""
        if not self.is_admin:
            return 0
        return self._in_period.filter(Transaction.kind.notin_(NO_CASH_KINDS), ~entry_seen()).count()

    @property
    def profit_and_loss(self):
        return profit_summary(self.business_id, self.start, self.end)

    @property
    def profit_of_each_product(self):
        return profit_by_product(self.business_id, self.start, self.end, limit=None)     # all: the page shows 10, the rest on request

    @property
    def loss_we_can_afford(self):
        return loss_capacity(self.business_id) if self.is_admin else None

    @property
    def salaried_staff(self):
        return salaried_count(self.business_id)

    @property
    def this_month_key(self):
        return period_key(business_today())

    @property
    def this_month_label(self):
        return period_label(self.this_month_key)

    @property
    def staff_paid_this_month(self):
        """People paid their whole salary this month."""
        return len(fully_paid(self.business_id, self.this_month_key))
