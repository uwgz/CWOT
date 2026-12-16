"""Where a money entry counts in profit: the one rule for the Finance page (profit.py) and AI suggests
(app/insights/business_analysis.py). No database here, so it can be tested and reused on its own."""
SALE_CASH = ("sale", "sale_payment")      # money received for orders: the order itself is counted in S


def classify(kind, category, source):
    """Where an entry counts in profit: "other_income", "running", "salaries", or None (owner & loans, refunds, stock,
    property, orders' cash). Shared by the Finance page and AI suggests."""
    if kind == "income":
        return None if source in SALE_CASH else "other_income"
    if kind in ("expense", "deprec"):
        return "running"
    if kind == "salary":
        return "salaries"
    return None     # stock (cost of goods sold when it sells), property (its deprec rows), owner & loans, refunds
