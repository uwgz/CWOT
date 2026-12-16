"""Copy the desktop app's words from app/translations/*.json into desktop/app/src/i18n/strings.json.

    python tools/desktop_strings.py

Server words the app shows go in KEYS."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYS = [
    "Copy line", "Mark as seen", "Mark as not seen",   # right-click menus (components/ContextMenu.tsx)
    # a Finance entry's type (app/models/business/finance.py KIND_LABELS, sent as kind_label), and the Finance tabs
    "Income", "Expense", "Salary", "Stock", "Property", "Owner & loans", "Refund", "Expenses", "Salaries",
    # words that come from the server and are shown through t(…): an order's steps, partner types, AI suggests
    "Received", "Picked", "On the way", "Delivered",
    "Customer", "Supplier", "Investor", "Bank / lender", "Partner business", "Other",
    "Do first", "More profit", "Worth a look", "Good to know",
    "Sales a month", "Gross margin", "Net profit a month", "Break-even sales", "Days of sales", "Sold so far",
    "Stock, at cost", "Salaries a month",
    # View full analysis (pages/Insights.tsx): the labels of its lists
    "First sale", "First stock", "First record of any kind", "Window", "Orders", "Returns", "Partners", "Products",
    "Stock movements", "Spoiled runs", "Money entries", "Employees", "Salary payments", "Sales", "Cost of goods sold",
    "Gross profit", "Running costs", "Other income", "Salaries paid", "Net", "Refunds", "Average order",
    "Customers named on orders", "Customers on the Partners page", "Returning customers",
    "Salaries (for the days each person was employed)", "Salaries a month from now", "Break-even sales a month",
    "More sales needed a month",
    "On a phone", "On a computer", "On the Windows app",   # Employees → Last seen (chosen in code: t(x ? a : b))
    # branches
    "Branch: {name}", "Switch to {name}", "You are now in {name}.",
    # Sales → receipt
    "Print receipt", "Give the customer a receipt for this sale", "Receipt", "Print", "Paper",
    "The receipt can't be printed from here. Try again.", "The receipt needs the internet. Check your connection and try again.",
    "58 and 80 mm are the rolls of receipt printers. In the print window, choose your printer.",
    # sign-in
    "Sign in to your business", "Business username", "e.g. onetransport", "Continue",
    "Need an account? Ask your business administrator to create one for you.", "Your own money?",
    "CountWell Personal", "About CountWell One", "Your business accountant", "on CountWell One", "Welcome back",
    "Change", "Username", "Password", "e.g. jody.d", "Forgot password?", "Sign in", "Signing in…", "Checking…",
    "Check your email", "Back to sign in",
    "We sent a 6-digit code to {email}. Enter it to finish signing in. It works for {minutes} minutes.",
    "Code", "Nothing after a minute? Look in {spam}, or {resend}.", "Spam", "send a new code",
    "You were signed out after {minutes} minutes without activity, to keep your money safe. Sign in again to continue where you were.",
    "Language", "Day / night mode", "Show or hide password", "Please enter your business username.",
    "Please enter your username.", "Please enter your password.",
    # temporary password
    "Choose your password", "You signed in with a temporary password. Choose your own password to continue.",
    "Current or temporary password", "New password", "Confirm new password", "At least 8 characters",
    "Includes a letter and a number", "Save password", "Saving…", "Not you?", "Sign out",
    "Type the new password again.",
    # the frame
    "Dashboard", "Sales", "Stock", "Finance", "Reports", "Employees", "Org chart", "Documents", "Surveys", "Notes",
    "Settings", "Profile", "Change password", "Switch business", "Messages", "Notifications", "Open the menu",
    "Administrator", "Manager", "Staff", "View only", "Open on the web", "Refresh",
    "{label} is coming to the desktop app soon. Until then, it opens in your browser, on the website.",
    # the Dashboard
    "Profit", "Money in", "Money out", "Net cash flow", "Stock alerts", "items", "All good", "Below minimum",
    "More in than out", "More out than in", "No income yet", "Margin {pct}%", "Number of sales", "Current staff",
    "Before: {n}", "Nothing to compare yet", "Money in vs money out by day", "Money in vs money out by week",
    "Money in vs money out by month", "Sales by day", "Sales by week", "Sales by month", "Reset zoom",
    "Drag a box over the chart to zoom in on those days and amounts.", "Money out — last {n} days",
    "Money out — all time", "Finance →", "Salaries — {month}", "Pay →", "paid", "Paid", "Still to pay",
    "Stock to watch", "Stock →", "Line = minimum level", "Recent sales", "Sales →", "No sales yet.",
    "No products yet.", "Nothing spent in this period.", "Net cash", "{n} sale", "{n} sales",
    "No sales and no money in or out.", "{n} quiet days in a row", "{n} quiet weeks in a row",
    "{n} quiet months in a row", "Date range", "Amount", "Share", "Salaries", "Every item is at or above its minimum",
    "vs previous {n} days", "All", "All time", "7 days", "15 days", "30 days", "90 days", "120 days", "180 days",
    "365 days", "Stock purchases", "in stock", "minimum", "amounts in {cur}",
    # Manufacturing (Stock → Recipes, Make; Reports → Production; Settings) and QoP
    "Recipes", "What one batch takes", "New recipe", "1 batch makes {n} {unit}", "Make", "Change the recipe", "A batch costs", "One costs", "Sells at", "{pct}% kept", "Costs are at today’s average cost of each input. Make takes the inputs out of stock and adds what was made, at what it really cost.", "No recipes yet. A recipe says what one batch takes, e.g. 25 kg flour, 2 kg sugar and 1 kg yeast make 200 bread.", "Add the first one with New recipe.", "An administrator adds them.", "Production", "The latest 10. The Production report shows them all, with what each product really costs.", "Nothing made yet. When you produce something, press Make on its recipe.", "Date", "Run #", "Made", "Batches", "Good", "Spoiled", "Used", "Other costs", "Cost of one", "Total", "Recorded by", "recipe: {n}", "Make again, like {no}", "Cancelled", "Cancel this run (made by mistake)", "Cancel {no}", "Cancel {no}?", "Its inputs go back into stock, what it made leaves stock, and its other costs leave Finance. It stays in this list, marked cancelled.", "Cancel the run", "Input", "Pick an input…", "Quantity", "Quantity of preference", "Only {n} in stock", "Remove", "Add an input", "Remove this recipe?", "The product and what was already made stay. You can write the recipe again later.", "Recipe", "What one batch takes, and what it makes", "Cancel", "Save recipe", "What it makes", "Pick a product…", "It’s a new product", "e.g. Bread 500 g", "Pick a product already in stock", "One batch makes", "Inputs come from your stock list: buy them first", "e.g. bake 35 minutes at 200°", "You keep", "The inputs leave stock, what you made arrives in Bulk H/W", "Save", "Filled from {no}: change what is different. Saving makes a new run with its own number.", "What you made", "Pick a recipe…", "What was really used", "From the recipe: change it if you used more or less, or add something", "How many came out", "Of which spoiled", "What they were", "e.g. firewood, electricity, a day’s worker", "Inputs", "Good ones", "Other costs are recorded in Finance as Production costs, and are part of what each one costs.", "Period", "Runs", "Cancelled runs left out", "{n} spoiled", "Of everything made", "Cost of production", "of which other costs {n}", "What each product really cost", "Per good one, against its price", "Product", "Kept", "{n} runs", "Nothing made in this period.", "Inputs used", "Against what the recipes planned", "Planned", "Difference", "Cost", "More was used than the recipes say: check the recipe, or where it goes.", "Nothing used in this period.", "Manufacturing", "For businesses that make what they sell: a bakery, a carpentry, soap or juice. Turned on, the Stock page gets recipes and a Make button, and Reports gets Production.", "On", "Off", "We buy and sell", "The app as it is: buy stock, sell it.", "We also make what we sell", "Recipes (what one batch takes), Make (the inputs leave stock, what you made arrives at what it really cost) and the Production report.",
    # Returns (Sales, Stock → Purchases) and the Manufacture page
    "Return", "Items come back into stock, the money goes back to the customer", "Money back", "Save return", "Item", "Can come back", "Coming back", "{n} already back", "Why it comes back", "e.g. damaged, wrong size", "The sale stays as it was. The return gets its own number, and the money paid back is recorded in Finance.", "Send back", "Items go back to the supplier, the money comes back", "bought", "already sent back", "each", "How many go back", "Why they go back", "The purchase stays as it was. The return gets its own number, and the money back is recorded in Finance.", "Manufacture", "Nothing made in this period. When you produce something, press Make on its recipe.", "Return: items come back, money goes back", "{n} returned", "money back", "{n} sent back", "Send back to the supplier: out of stock, money comes back", "Returned by a customer", "Sent back to the supplier", "Used to make",
]


def found_in_app():
    """Every t("…") / tm("…") sentence written in the app's code (desktop/app/src)."""
    import re

    pattern = re.compile(r'\bt[m]?\(\s*"((?:[^"\\]|\\.)+)"')
    # t(n === 1 ? "{n} order" : "{n} orders"): both sentences of a one-or-many choice
    choice = re.compile(r'\bt[m]?\(\s*[^"()?]{1,80}\?\s*"((?:[^"\\]|\\.)+)"\s*:\s*"((?:[^"\\]|\\.)+)"')
    seen = []
    for folder, _, files in os.walk(os.path.join(ROOT, "desktop", "app", "src")):
        for name in sorted(files):
            if name.endswith((".ts", ".tsx")):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    code = f.read()
                found = pattern.findall(code) + [text for pair in choice.findall(code) for text in pair]
                for text in found:
                    if text not in seen:
                        seen.append(text)
    return seen


def main():
    keys = list(dict.fromkeys(KEYS + found_in_app()))
    out = {}
    for lang in ("fr",):
        with open(os.path.join(ROOT, "app", "translations", f"{lang}.json"), encoding="utf-8") as f:
            catalog = json.load(f)
        out[lang] = {k: catalog[k] for k in keys if k in catalog}
    target = os.path.join(ROOT, "desktop", "app", "src", "i18n", "strings.json")
    with open(target, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
        f.write("\n")
    missing = [k for k in keys if k not in out["fr"]]
    print(f"{target}: {len(keys)} sentences" + (f", not translated yet: {missing}" if missing else ""))


if __name__ == "__main__":
    main()
