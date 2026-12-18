"""Where a money entry counts in profit: the one rule for the Finance page (profit.py) and AI suggests
(app/insights/business_analysis.py). No database here, so it can be tested and reused on its own."""
def classify(kind, category, source):
    """Where an entry counts in profit: "other_income", "running", "salaries", or None (orders' money — the orders
    themselves are the sales —, owner & loans, refunds, stock, property). Shared by the Finance page and AI suggests."""
    if kind == "income":
        return "other_income"
    if kind in ("expense", "deprec"):
        return "running"
    if kind == "salary":
        return "salaries"
    return None     # stock (cost of goods sold when it sells), property (its deprec rows), owner & loans, refunds
