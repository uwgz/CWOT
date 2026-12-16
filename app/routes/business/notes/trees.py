"""Formula trees for the Notes: each figure broken down until every branch ends in something typed, a setting, or
a count. A node is T(formula, meaning, mark, children); mark: "typed" ◆, "choice" ◇, "count" #, "see:<tree id>" ↺,
or None. Notation: app/utils/mathfmt.py."""


def T(formula, meaning, mark=None, *kids):
    return {"f": formula, "say": meaning, "mark": mark, "kids": list(kids)}


MARKS = {"typed": ("◆", "typed into CountWell One"), "choice": ("◇", "a setting you choose"),
         "count": ("#", "counted or measured"), "see": ("↺", "broken down in another tree")}

TREES = [
    {"id": "tree-profit", "title": "Net profit", "source": "app/routes/business/finance/profit.py",
     "root": T(r"NP = GP + O − OpEx − W", "net profit (negative = net loss)", None,
               T(r"GP = S − COGS", "gross profit", None,
                 T(r"S = \sum_{j=1}^{N} s_{j}", "orders, counted when made (paid or still pending)", None,
                   T(r"N", "number of orders in the period", "count"),
                   T(r"s_{j} = \sum_{i} q_{ij} × P_{ij}", "total of order j", None,
                     T(r"q_{ij}", "items of product i in order j", "typed"),
                     T(r"P_{ij}", "price of one item in order j (starts at the selling price)", "typed"))),
                 T(r"COGS = \sum_{i} q_{i}^{sold} × \bar{c}_{i}", "cost of goods sold", None,
                   T(r"q_{i}^{sold} = \sum_{j} q_{ij}", "items of product i sold", "see:tree-profit"),
                   T(r"\bar{c}_{i}", "average cost of product i when it was sold", "see:tree-stock"))),
               T(r"O = \sum_{a} o_{a}", "other income", None,
                 T(r"o_{a}", "each income entry that is not an order from the Orders page and not financing: "
                             "Rental income, Service fees, Interest, Grants, Other", "typed")),
               T(r"OpEx = \sum_{a} x_{a} + Dep", "running costs (operating expenses)", None,
                 T(r"x_{a}", "each expense entry except stock bought on the Stock page, equipment and financing: "
                             "rent, bills, transport, repairs, loan interest …", "typed"),
                 T(r"Dep", "depreciation: equipment's monthly share", "see:tree-equipment")),
               T(r"W = \sum_{u} (w_{u} + b_{u})", "salaries paid", None,
                 T(r"w_{u}", "monthly salary of team member u", "typed"),
                 T(r"b_{u}", "bonus paid to u (0 if none)", "typed"))),
     "after": [r"GM = \frac{GP}{S} × 100", r"NM = \frac{NP}{S + O} × 100", r"\text{Payroll} = \sum_{u} w_{u}"]},

    {"id": "tree-equipment", "title": "Equipment and depreciation", "source": "app/routes/business/finance/depreciation.py",
     "root": T(r"Dep = \sum_{e} d_{e} × \frac{days_{e}}{days_{month}}", "depreciation in the period", None,
               T(r"d_{e} = \frac{c_{e}}{L_{e}}", "share of equipment e a month (straight-line)", None,
                 T(r"c_{e}", "what equipment e cost (an Equipment expense, or a rental item's purchase)", "typed"),
                 T(r"L_{e}", "its useful life in months (36 if not given)", "typed")),
               T(r"days_{e}", "days of the period inside one of its months of life (from the month it was bought)",
                 "count")),
     "after": [r"\text{Book value}_{e} = c_{e} − d_{e} × \text{months used}",
               r"\sum_{k=1}^{L} d_{e,k} = c_{e}   (the months share the cost exactly)"]},

    {"id": "tree-pending", "title": "Money still to receive from orders", "source": "app/routes/business/sales/services.py",
     "root": T(r"AR = \sum_{j} (s_{j} − r_{j})", "still to be paid by customers (accounts receivable)", None,
               T(r"s_{j}", "total of order j", "see:tree-profit"),
               T(r"r_{j} = r_{j}^{now} + \sum r_{j}^{later}", "received for order j", None,
                 T(r"r_{j}^{now}", "received when the order was made", "typed"),
                 T(r"r_{j}^{later}", "each payment received afterwards (Receive)", "typed"))),
     "after": [r"s_{j} − r_{j}^{now} ≤ 0.25 × s_{j}   (at most 25% may wait)"]},

    {"id": "tree-stock", "title": "Stock value and average cost", "source": "app/routes/business/stock/costing.py",
     "root": T(r"V = \sum_{i} V_{i}", "stock value (what everything in stock cost)", None,
               T(r"V_{i} = q_{i}^{left} × \bar{c}_{i}", "what the stock of product i cost", None,
                 T(r"q_{i}^{left} = \sum q_{i}^{buy} − q_{i}^{sold}", "items of i left", None,
                   T(r"q_{i}^{buy}", "items in each purchase of i", "typed"),
                   T(r"q_{i}^{sold}", "items of i sold", "see:tree-profit")),
                 T(r"\bar{c}_{i} = \frac{V_{i}^{before} + q^{buy} × c^{buy}}{q_{i}^{before} + q^{buy}}",
                   "weighted average cost, worked out again at each purchase (an order doesn't change it)", None,
                   T(r"V_{i}^{before}, q_{i}^{before}", "the stock of i just before that purchase", "see:tree-stock"),
                   T(r"q^{buy}, c^{buy}", "items and cost of one item in that purchase", "typed")))),
     "after": [r"\text{Low when } q_{i}^{left} < min_{i}", r"min_{i} = \max(1, \round(0.25 × q_{i}^{first}))",
               r"\sum \text{purchases} = COGS + V"]},

    {"id": "tree-price", "title": "Suggested selling price", "source": "app/routes/business/stock/pricing.py",
     "root": T(r"P_{i} = P^{*}_{i} \text{ rounded up, then adjusted to nearby shops}", "the price you set", "choice",
               T(r"P^{*}_{i} = c_{i} × (1 + e + k)", "suggested price", None,
                 T(r"c_{i} = p_{i} × (1 + t)", "landed cost of one item", None,
                   T(r"p_{i}", "cost of one item in the latest purchase", "typed"),
                   T(r"t = \frac{T}{\sum_{i} p_{i} × q_{i}^{buy}}", "transport rate (0 when transport is already in "
                                                                     "p or recorded as an expense)", None,
                     T(r"T", "transport bill of the delivery", "typed"),
                     T(r"q_{i}^{buy}", "items of i in that delivery", "typed"))),
                 T(r"e = \frac{OpEx_{90} + W_{90}}{COGS_{90}}", "expense rate", None,
                   T(r"OpEx_{90}, W_{90}", "running costs (with depreciation) and salaries of the last 90 days",
                     "see:tree-profit"),
                   T(r"COGS_{90}", "cost of goods sold in the last 90 days (before the first order: stock bought)",
                     "see:tree-profit")),
                 T(r"k", "the share you keep", "choice"))),
     "after": [r"μ = \frac{P_{i} − c_{i}}{c_{i}}", r"m = \frac{P_{i} − c_{i}}{P_{i}} = \frac{μ}{1 + μ}"]},

    {"id": "tree-cash", "title": "Net cash flow", "source": "app/routes/business/dashboard/services.py",
     "root": T(r"NCF = M_{in} − M_{out}", "net cash flow", None,
               T(r"M_{in} = R_{S} + O + F_{in}", "money in", None,
                 T(r"R_{S}", "money received for orders: when the order was made and payments afterwards", "see:tree-pending"),
                 T(r"O", "other income", "see:tree-profit"),
                 T(r"F_{in}", "Owner investment + Loan received entries", "typed")),
               T(r"M_{out} = Buy + X + Eq + W + F_{out}", "money out", None,
                 T(r"Buy = \sum_{i} q_{i}^{buy} × p_{i}", "stock bought on the Stock page", "typed"),
                 T(r"X", "running costs paid (the x entries)", "see:tree-profit"),
                 T(r"Eq", "equipment paid for, in full on the day", "typed"),
                 T(r"W", "salaries paid", "see:tree-profit"),
                 T(r"F_{out}", "Loan repayment + Owner withdrawal entries", "typed"))),
     "after": []},

    {"id": "tree-loss", "title": "How much loss can we afford?", "source": "app/routes/business/finance/capacity.py",
     "root": T(r"H = A − B", "headroom (negative = over the limit)", None,
               T(r"A = \frac{\max(L, 0)}{T_{p}}", "loss you can afford a month", None,
                 T(r"T_{p}", "months to become profitable (12)", "choice"),
                 T(r"L = N − R", "loss you can take in total", None,
                   T(r"N = C − D", "net cash", None,
                     T(r"C = C_{0} + M_{in}' − M_{out}'", "cash on hand", None,
                       T(r"C_{0}", "bank + mobile money + till, counted at Update cash", "count"),
                       T(r"M_{in}', M_{out}'", "money in and out recorded after that count", "see:tree-cash")),
                     T(r"D = \max(0, D_{0} + F_{loan}' − F_{repaid}')", "debts", None,
                       T(r"D_{0}", "debts entered at Update cash", "typed"),
                       T(r"F_{loan}', F_{repaid}'", "Loan received and Loan repayment recorded after that count",
                         "typed"))),
                   T(r"R = r × \bar{F}", "safety reserve", None,
                     T(r"r", "reserve months (3)", "choice"),
                     T(r"\bar{F} = \frac{1}{n_{m}} \sum_{j=1}^{n_{m}} (X_{j} + W_{j})",
                       "fixed costs a month (cash, so no depreciation and no equipment)", None,
                       T(r"n_{m}", "complete months measured, up to 3 (a newer business: days so far ÷ 30.44)",
                         "count"),
                       T(r"X_{j}, W_{j}", "running costs paid and salaries of month j", "see:tree-cash"))))),
               T(r"B = \frac{1}{n_{m}} \sum_{j=1}^{n_{m}} (Out_{j} − In_{j})", "net burn rate", None,
                 T(r"Out_{j} = Buy_{j} + X_{j} + Eq_{j} + W_{j}", "cash out in month j, financing left out", "see:tree-cash"),
                 T(r"In_{j} = R_{S,j} + O_{j}", "cash in in month j, financing left out", "see:tree-cash"))),
     "after": [r"\text{Runway} = \frac{N}{B}", r"\text{Reserve reached} = \frac{L}{B}   (when B > 0)"]},

    {"id": "tree-rental", "title": "Rental break-even", "source": "app/routes/business/rentals/services.py",
     "root": T(r"\text{Break-even when } E ≥ K", "the item has paid for itself", None,
               T(r"K", "what the item(s) cost", "typed"),
               T(r"E = \sum_{a} R_{a} − \sum_{a} X_{a}", "what the item has earned", None,
                 T(r"R_{a}", "each rent received (Finance → Rental → Income)", "typed"),
                 T(r"X_{a}", "each expense on the item (Finance → Rental → Expense)", "typed"))),
     "after": [r"b = ⌊\frac{E}{K} × 100⌋", r"n = \frac{K − E}{\bar{e}}", r"\bar{e} = \frac{E}{τ}",
               r"τ = \max(1, 12(Y − Y_{0}) + (mo − mo_{0}) − [d < d_{0}])"]},

    {"id": "tree-roi", "title": "Return on investment", "source": "app/routes/business/notifications/services.py",
     "root": T(r"ROI = \frac{\sum NP}{I} × 100", "return on investment", None,
               T(r"\sum NP", "net profit since the start", "see:tree-profit"),
               T(r"I", "Owner investment entries, added up", "typed")),
     "after": []},

    {"id": "tree-dashboard", "title": "Dashboard change and average order", "source": "app/routes/business/dashboard/services.py",
     "root": T(r"Δ\% = \frac{X_{t} − X_{t−1}}{|X_{t−1}|} × 100", "change against the period before", None,
               T(r"X_{t}", "the figure this period (orders, profit, money in …)", "see:tree-profit"),
               T(r"X_{t−1}", "the same figure for the period before (the same days, for This month)", "see:tree-profit")),
     "after": [r"\bar{s} = \frac{S}{N}"]},
]

TREE_TITLES = {t["id"]: t["title"] for t in TREES}


def flatten(node):
    """All the words of a tree, for the Notes search."""
    out = [node["f"], node["say"]]
    for kid in node["kids"]:
        out.extend(flatten(kid))
    return out
