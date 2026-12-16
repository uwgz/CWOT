"""Notes: plain-language explanations of every page and term (sections linked as /notes/#loss-capacity), with
formulas and worked examples. Keep them in step with the code."""

from app.routes.business.notes.trees import TREES

GUIDE = [
    {
        "id": "basics", "title": "Signing in and access", "icon": "key",
        "intro": "Each business has its own private workspace. Nothing is shared between businesses.",
        "terms": [
            {"id": "business-username", "term": "Business username",
             "text": "One word that identifies your business when signing in, for example onetransport. "
                     "Letters and numbers only, no spaces. It is shown next to the business name at the top of every page, "
                     "and once you are signed in your pages are at /your-business-username/…, for example /onetransport/stock/."},
            {"id": "currency", "term": "Currency",
             "text": "Every amount in a business — prices, orders, expenses, salaries — is in one currency. Currencies with cents "
                     "(USD, KES, EUR …) take up to 2 decimals, e.g. 12.50; RWF, UGX and BIF are whole numbers. "
                     "The platform picks it when it creates the business. Before anything is recorded, the administrator "
                     "confirms it or changes it in Settings (Dashboard → Settings). After that, or as soon as anyone "
                     "records an order, a stock purchase, a money entry or a salary, it can't be changed."},
            {"id": "username", "term": "Username and password",
             "text": "Each person has their own username (for example jody.d) and password inside the business."},
            {"id": "forgot-password", "term": "Forgot password?",
             "text": "On the sign-in page, after the business username, click Forgot password? and type your username or "
                     "email. If your account has an email address, a link to choose a new password is emailed to you. "
                     "The link works for 60 minutes and only once, and you get an email when the password is changed. "
                     "No email on your account? Your administrator can give you a new temporary password instead. "
                     "The platform administrator has the same link on the platform sign-in page."},
            {"id": "temporary-password", "term": "Temporary password",
             "text": "Given when a manager adds a team member or resets a password. It works once: the person must choose "
                     "their own password the first time they sign in. After 5 wrong tries an account is locked for 15 minutes."},
            {"id": "platform-admin", "term": "Platform administrator",
             "text": "The person who runs CountWell One itself, not part of any business. They sign in with an email from the "
                     "link on the sign-in page, create each business with its username and first administrator, and can "
                     "switch a business off or give its administrator a new temporary password. They never see a "
                     "business's orders, stock or money."},
            {"id": "subscription", "term": "CountWell One subscription",
             "text": "Each business pays a monthly (or 3-month, 6-month or yearly) fee to use CountWell One, directly to the "
                     "platform administrator, who records the payment. The month a business is created is free. If a "
                     "month starts and it hasn't been paid, the business is switched off — nobody can sign in, but all "
                     "its data is kept — and paying switches it back on straight away. From the 25th, administrators "
                     "get an email and a notification if next month isn't paid yet, and a receipt by email when a "
                     "payment is recorded. Nothing about it needs to be done inside the business."},
            {"id": "roles", "term": "Access level (role)",
             "text": "What a person can open. View only: Org chart, Documents shared with them and Notes. Staff: also Orders and Stock (record orders). "
                     "Manager: also Dashboard (orders and stock), Team and buying stock. "
                     "Administrator: everything, including Finance, salaries, the money figures on the Dashboard, "
                     "and changing or deleting what was recorded (see Checking and fixing records)."},
        ],
    },
    {
        "id": "checking", "title": "Checking and fixing records", "icon": "eye",
        "intro": "Staff and managers record; administrators check and, if needed, correct.",
        "terms": [
            {"id": "seen", "term": "Seen (the eye)",
             "text": "Every order, stock purchase and Finance entry has an eye. A crossed-out grey eye means no administrator "
                     "has checked it yet; a blue eye means one has. Administrators click the eye to switch it on or off. "
                     "Switching it on tells the person who recorded it (a notification); switching it off takes that "
                     "notification back. What an administrator records is seen straight away. The blue number next to "
                     "Orders and Stock in the sidebar counts what is not seen yet. Everyone else can see the eye but not click it."},
            {"id": "edit-records", "term": "Edit · Delete (administrators only)",
             "text": "Only administrators can change or delete what was recorded, using the pencil at the end of a row: "
                     "orders, stock purchases, income and expenses, salary payments, team members, selling prices, minimum "
                     "levels and partners. Everything that depends on it follows: editing or deleting an order puts its "
                     "items back in stock and changes the income; a stock purchase changes the stock and its Finance entry. "
                     "Every change is written to the activity log."},
            {"id": "edit-limits", "term": "What can't be changed",
             "text": "A purchase can't go below what has already been sold from it, because those items are gone. "
                     "Entries in Finance that come from Orders, Stock or Payroll are changed on that page, so the two "
                     "never disagree. A salary payment keeps the salary it was paid with: only the date and bonus can "
                     "change, or Undo removes it so the month can be paid again. A deleted record's number is "
                     "never given to anything else. Changing a team member's salary affects "
                     "future payments only."},
        ],
    },
    {
        "id": "formulas", "title": "Reading the formulas", "icon": "chart",
        "intro": "The formulas in these notes are written the way accounting and finance textbooks write them. Each one "
                 "is followed by a \"where\" list that says what every letter stands for. These conventions are used "
                 "throughout.",
        "terms": [
            {"id": "notation-letters", "term": "Letters, subscripts and averages",
             "text": "A letter stands for an amount (S for sales, W for salaries). A small letter or number below it says "
                     "which one: c with a small i is the cost of product i; OpEx with a small j is the running costs of month "
                     "j. A bar over a letter means an average.",
             "formula": [r"x_{i} \text{ = the value of x for item i}", r"\bar{x} = \frac{1}{n} \sum_{i=1}^{n} x_{i}"],
             "where": [(r"n", "how many items (or months) there are"), (r"\bar{x}", "the average (mean) of the n values")]},
            {"id": "notation-sum", "term": "The sum sign Σ",
             "text": "Σ means \"add up\". The line under it says where to start counting and the number above it where "
                     "to stop: add the value for item 1, item 2 … up to item n.",
             "formula": [r"\sum_{i=1}^{3} q_{i} = q_{1} + q_{2} + q_{3}"],
             "example": "Three products with 4, 10 and 6 items in stock: Σ q = 4 + 10 + 6 = 20 items."},
            {"id": "notation-percent", "term": "Rates and percentages",
             "text": "A rate is a share written as a decimal: 15% is 0.15. Multiplying by 100 turns a rate into a "
                     "percentage. Inside formulas, rates are used as decimals: (1 + 0.15) = 1.15.",
             "formula": [r"\text{percentage} = \text{rate} × 100"]},
        ],
    },
    {
        "id": "formula-trees", "title": "Formula trees", "icon": "org",
        "intro": "Every figure CountWell One works out, from the top down: the result first, then what it is made of, "
                 "until every branch ends in something you type in (◆), a setting you choose (◇) or a count (#). "
                 "↺ means that part is broken down in another tree. The same letters as the rest of these notes.",
        "terms": [{"id": t["id"], "term": t["title"], "text": "", "tree": t} for t in TREES],
    },
    {
        "id": "dashboard", "title": "Dashboard", "icon": "dashboard",
        "intro": "The business at a glance. Everything is read from what is recorded in Orders, Stock and Finance.",
        "terms": [
            {"id": "date-range", "term": "7 · 15 · 30 · 90 · 120 · 180 · 365 days · All time",
             "text": "Chooses the period for the boxes, the chart and the money-out circle, counted back from today: "
                     "7 days is today and the 6 days before it. Up to 30 days the chart is shown day by day, up to 180 days "
                     "week by week, longer month by month. The choice is kept until you sign out. The salaries card "
                     "always shows this month."},
            {"id": "comparison", "term": "▲ / ▼ % vs previous 7 days",
             "text": "How much a figure went up or down compared with the same number of days just before: the last 7 "
                     "days are compared with the 7 days before them, the last 30 days with the 30 before. All time has "
                     "nothing before it to compare with.",
             "formula": [r"Δ% = \frac{X_{t} − X_{t−1}}{|X_{t−1}|} × 100"],
             "where": [(r"X_{t}", "the figure for the period shown (orders, profit …)"),
                       (r"X_{t−1}", "the same figure for the period just before; |…| = without its minus sign, so a "
                                    "smaller loss still shows ▲"),
                       (r"Δ%", "the change in percent: ▲ when positive, ▼ when negative")],
             "example": "Orders 4,600,000 this month against 4,000,000 last month: (4,600,000 − 4,000,000) ÷ 4,000,000 × 100 = ▲ 15%."},
            {"id": "money-in-out", "term": "Money in · Money out",
             "text": "Money in is orders plus any other income recorded, owner investment, loans and refunds from suppliers. Money out "
                     "is stock bought, property bought, expenses, salaries, owner & loans out and refunds to customers, "
                     "counted on the day they are paid.",
             "formula": [r"M_{in} = S + O + F_{in} + R_{in}", r"M_{out} = Buy + P + OpEx + W + F_{out} + R_{out}"],
             "where": [(r"S", "sales"), (r"O", "other income (rent received, service fees …)"),
                       (r"F_{in}", "financing received: owner investment, loans received"),
                       (r"Buy", "stock bought on the Stock page"), (r"P", "property bought (equipment, rental property)"),
                       (r"OpEx", "expenses"), (r"W", "salaries paid"),
                       (r"F_{out}", "financing paid out: loan repayments, owner withdrawals"),
                       (r"R_{in}, R_{out}", "refunds from suppliers, refunds to customers")]},
            {"id": "stock-alerts", "term": "Stock alerts",
             "text": "How many products have fewer items than their minimum level. See Stock → Minimum level."},
        ],
    },
    {
        "id": "sales", "title": "Orders", "icon": "cart",
        "intro": "Every order takes the items out of stock and adds the money to Finance as income, in one step.",
        "terms": [
            {"id": "invoice-number", "term": "Transaction number (S-INV-12)",
             "text": "Every record gets one automatically: the kind of record and a number that counts up — REN-01, REN-02 … "
                     "REN-99, then REN-100 and so on. Each kind counts on its own: S-INV order (invoice), INC income, "
                     "EXP expense, P-INV stock purchase, SRL salary, REN rental and property. The Finance entry an order, purchase or "
                     "salary makes has the same number, so you can find one from the other. A deleted record's number is never given to another, so a gap shows something "
                     "was removed. Search for a number on any page."},
            {"id": "unit-price", "term": "Unit price",
             "text": "Price of one item in this order. It starts at the product's selling price; you can change it for this order only."},
            {"id": "pending-sale", "term": "Paid · not paid · part paid",
             "text": "A walk-in customer pays in full when the order is made. A saved partner's order starts not paid: "
                     "they pay later, from the order's ⋮ menu › Pay…, all at once or in parts. After each "
                     "payment at least 75% of the order must be paid, and what the partner still owes (this order and "
                     "their other part-paid ones) can't go above 5,000. The order counts in profit on its date; the "
                     "money counts in Finance when it arrives.",
             "formula": [r"\text{paid} \ge 0.75 \times s", r"\sum \text{still owed by the partner} \le 5000"],
             "where": [(r"s", "the order's total")],
             "example": "An order of 20,000: they can pay 15,000 now and 5,000 later — not 14,000."},
            {"id": "order-steps", "term": "Order steps (status)",
             "text": "A walk-in customer's order is handed over at once. A partner's order gets steps: Received → "
                     "Picked → On the way → Delivered. Anyone who records orders moves it on: right-click the order › "
                     "Change status. Each step keeps who set it and when: ⋮ › History shows every change to the order. When the "
                     "customer is a saved partner with an email, they get a short email at each step."},
            {"id": "order-customer", "term": "Customer · walk-in · partner",
             "text": "Pick the customer in the order: Walk-in customer (pays in full now), or a saved partner (their phone, "
                     "email and address come with them). Anyone who takes goods and pays later must be a partner: add "
                     "them on the Partners page first. Change it later: right-click the order › Change customer"},
            {"id": "average-sale", "term": "Average order",
             "text": "What a customer spends on average in one order (in finance books: average transaction value).",
             "formula": [r"\bar{s} = \frac{1}{N} \sum_{j=1}^{N} s_{j}"],
             "where": [(r"s_{j}", "the total of order j this month"), (r"N", "the number of orders this month"),
                       (r"\bar{s}", "the average order")],
             "example": "40 orders adding up to 3,200,000 → 3,200,000 ÷ 40 = 80,000."},
            {"id": "top-customers", "term": "Top customers · Top products",
             "text": "Customers by how much they bought this year; products by how much they sold for this month."},
        ],
    },
    {
        "id": "stock", "title": "Stock", "icon": "box",
        "intro": "What you have to sell, what it cost you and when to buy more.",
        "terms": [
            {"id": "sku", "term": "SKU (product code)",
             "text": "A short code made automatically from the first 4 letters of the name and 4 random numbers, for "
                     "example RICE4821. You can search by it when selling or buying."},
            {"id": "unit-cost", "term": "Cost (unit cost) · average cost",
             "text": "Cost is what you paid for one item in your most recent purchase; the Price calculator starts from "
                     "it. The stock value and the cost of goods sold use the weighted average cost instead: what the items "
                     "in stock cost you on average, worked out again at every purchase (an accounting method accepted by "
                     "IAS 2). That keeps the books exact when prices change: everything you paid for stock is either cost "
                     "of goods sold or still in stock.",
             "formula": [r"\bar{c}_{i} = \frac{V_{i}^{before} + q^{buy} × c^{buy}}{q_{i}^{before} + q^{buy}}",
                         r"\sum \text{purchases} = COGS + V"],
             "where": [(r"V_{i}^{before}, q_{i}^{before}", "what the stock of product i cost, and how many, just before a purchase"),
                       (r"q^{buy}, c^{buy}", "items in that purchase and the cost of one"),
                       (r"\bar{c}_{i}", "the average cost of one item of i after the purchase; an order doesn't change it")],
             "example": "10 bags at 100 and then 10 at 120: average 110. Selling 10 costs 1,100 (not 1,200), and the 10 "
                        "left are worth 1,100. 1,100 + 1,100 = the 2,200 paid."},
            {"id": "selling-price", "term": "Selling price",
             "text": "What a customer pays for one item. Set it with the Price button: it suggests a price from your "
                     "costs, and you change it if you need to. A new product starts at cost + 25% until you have used the "
                     "Price calculator once; after that it gets a price worked out with your own percentages. "
                     "See Setting prices below for how to choose a good price."},
            {"id": "delete-product", "term": "Deleting a product",
             "text": "Administrators can delete a product once nothing about it is left: no purchase, no opening stock "
                     "and no order. Delete its orders first (that puts the items back), then its purchases; the product's "
                     "🗑 button then appears. Its places in the locations and its moves go with it. A product with "
                     "history can't be deleted, so the records about it stay correct."},
            {"id": "minimum-level", "term": "Minimum level · Low",
             "text": "When the number in stock falls below the minimum, the product shows Low and managers get a notification. "
                     "A new product's minimum starts at 25% of the first quantity bought; change it with the Min button.",
             "formula": [r"min = \max(1, \round(0.25 × q^{first}))", r"\text{Low when } q < min"],
             "where": [(r"min", "the minimum level"), (r"q^{first}", "the quantity of the first purchase"),
                       (r"q", "the items in stock now")],
             "example": "First purchase of 40 bags → minimum 10. With 9 left it shows Low."},
            {"id": "stock-value", "term": "Stock value",
             "text": "What everything in stock cost you (inventory valued at cost).",
             "formula": [r"V = \sum_{i=1}^{n} q_{i} × \bar{c}_{i}"],
             "where": [(r"V", "the stock value"), (r"n", "the number of products"),
                       (r"q_{i}", "items of product i in stock"), (r"\bar{c}_{i}", "the average cost of product i (see Cost · average cost)")],
             "example": "20 bags at an average of 38,000 + 15 cans at 12,000 → 760,000 + 180,000 = 940,000."},
            {"id": "stock-movement", "term": "Stock movement",
             "text": "Every change to stock is recorded: opening stock, purchase (+) and order (−), with the date, who did it "
                     "and the location. Moves between locations are listed under Locations → Recent moves."},
            {"id": "buy-stock", "term": "Buy stock (refill / new product)",
             "text": "Refill adds to a product you already have; New product creates one. Both are recorded in Finance as "
                     "Stock (category Stock purchases) on the date you choose — not as an expense: the goods are counted "
                     "in stock and become cost of goods sold when they sell. The items arrive in Bulk H/W."},
            {"id": "locations", "term": "Locations",
             "text": "The places where you keep stock — a shelf, a room, a fridge — named the way your shop is laid out "
                     "(Stock → Locations → Add location). A product can be in several locations, and a location holds many "
                     "products. Bulk H/W is always there: bought stock arrives in it, and managers get a "
                     "notification to move it to its place."},
            {"id": "move-stock", "term": "Move stock (refill a location)",
             "text": "Press Move on a product, pick where it is now and where it goes, and how many. The total in stock "
                     "doesn't change, only where it is. Moving into a location that already has that product is a refill. "
                     "You can also create a new location while moving."},
            {"id": "pick-order", "term": "Which location an order takes from",
             "text": "An order takes from the location with the fewest first, then the next fewest, so small leftovers don't "
                     "stay scattered. Example: 10 in A, 35 in B and 400 in C; selling 100 takes 10 from A, 35 from B and "
                     "55 from C. After saving, the order tells you where to take each item from (also shown when you point "
                     "at the order in the list)."},
        ],
    },
    {
        "id": "pricing", "title": "Setting prices", "icon": "cash",
        "intro": "How to choose a selling price that pays for the goods, your running costs and you — the method the "
                 "Price button on the Stock page uses. It is a suggestion: you always decide the final price.",
        "terms": [
            {"id": "price-method", "term": "The method, step by step",
             "text": "Start from what one item really costs you, add your running costs and what you want to keep, then "
                     "check the price against nearby shops.",
             "formula": [r"c = p_{s} × (1 + t)", r"P^{*} = c × (1 + e + k)",
                         r"P = \text{P* rounded up to a tidy price, then adjusted to the market}"],
             "where": [(r"p_{s}", "the supplier's price for one item"), (r"t", "the transport rate (see Transport %)"),
                       (r"c", "the landed cost: what one item really costs you"),
                       (r"e", "the expense rate (see Expenses %)"), (r"k", "the rate you keep for yourself (see You keep %)"),
                       (r"P^{*}", "the suggested price"), (r"P", "the price you finally choose")],
             "example": "Supplier price 25,000, transport 2% → cost 25,500. Expenses 15% + keep 10% = 25% → "
                        "25,500 × 1.25 = 31,875 → suggested 31,900. In symbols: c = 25,000 × 1.02 = 25,500; "
                        "P* = 25,500 × (1 + 0.15 + 0.10) = 31,875."},
            {"id": "price-transport", "term": "Transport % (many products at once)",
             "text": "When one delivery brings many different products, don't split the transport item by item. Turn it "
                     "into a percentage of the order and add the same percentage to every product: dearer items carry "
                     "more of it, which is fair. Count transport once only: either here (and the transport bill is not "
                     "typed as an expense), or as a Transport & fuel expense — then Expenses % already includes it, so "
                     "leave Transport % at 0.",
             "formula": [r"t = \frac{T}{\sum_{i=1}^{n} p_{i} × q_{i}}"],
             "where": [(r"T", "the transport bill for the whole delivery"), (r"n", "the number of products in the delivery"),
                       (r"p_{i}", "the supplier price of product i"), (r"q_{i}", "how many of product i came"),
                       (r"t", "the transport rate, the same for every product of that delivery")],
             "example": "10,000 items worth 5,000,000, transport 100,000 → 2%. Every item: supplier price × 1.02."},
            {"id": "price-expenses", "term": "Expenses %",
             "text": "Rent, salaries, electricity and your other running costs must be paid from what your items sell "
                     "for. This percentage is the share each item has to carry. CountWell One works it out for you from the "
                     "last 3 months (before your first order, from what you bought), and you can change it.",
             "formula": [r"e = \frac{OpEx + W}{COGS}"],
             "where": [(r"OpEx", "running costs of the last 90 days (rent, bills, transport, depreciation …; no stock purchases)"),
                       (r"W", "salaries paid in the last 90 days"),
                       (r"COGS", "cost of goods sold in the same 90 days (before the first order: the stock bought)"),
                       (r"e", "the expense rate; × 100 gives the Expenses % shown")],
             "example": "Expenses 600,000 a month, goods sold that cost you 4,000,000 → 15%."},
            {"id": "price-keep", "term": "You keep %",
             "text": "What is left for you after the goods and all expenses are paid — your real profit. If you work in the "
                     "business without a salary, this is your pay, so don't set it too low. 10% is a common start.",
             "formula": [r"\text{profit per item} = c × k"],
             "where": [(r"c", "the landed cost of one item"), (r"k", "the rate you keep")],
             "example": "c = 25,500 and k = 10% → about 2,550 per item for you, once expenses are paid."},
            {"id": "price-markup", "term": "Markup and margin",
             "text": "Two ways to say how much you add, and they are easy to mix up. Markup compares the profit with the "
                     "cost; margin compares it with the price. CountWell One's percentages are markups (on the cost).",
             "formula": [r"μ = \frac{P − c}{c}", r"m = \frac{P − c}{P}", r"m = \frac{μ}{1 + μ}   μ = \frac{m}{1 − m}"],
             "where": [(r"P", "the selling price"), (r"c", "the cost of one item"),
                       (r"μ", "the markup rate (profit compared with the cost)"),
                       (r"m", "the margin rate (profit compared with the price)")],
             "example": "Cost 25,000, price 31,250: markup 25%, margin 20%. A 25% margin needs a 33% markup."},
            {"id": "price-market", "term": "Nearby shops",
             "text": "Your costs give the lowest price; your customers give the highest. If nearby shops sell the same item "
                     "clearly cheaper, lower yours — but never below cost + transport, or you lose money on every order. If "
                     "they are clearly dearer, you can go a little higher. Compete on service and reliability rather than "
                     "on being the cheapest: low prices are hard to raise later."},
            {"id": "price-by-type", "term": "Typical markups",
             "text": "A rough guide, not a rule. Everyday goods that sell fast (rice, sugar, oil) usually carry thin "
                     "markups, about 10–25%, because you earn by selling many. Slower or specialised items (tools, "
                     "cosmetics, spare parts) often carry 40–100%, because they stay on the shelf longer."},
            {"id": "price-check", "term": "Checking your prices",
             "text": "Look again once a month. The Price window tells you as you type: red when the price is below what "
                     "the item costs you, orange when it doesn't cover its share of expenses, green with what you keep per "
                     "item. The Finance profit report shows which products really make money. A product that sells well "
                     "with thin profit can often go up a little; one that hardly sells may be too dear."},
        ],
    },
    {
        "id": "rentals", "title": "Property", "icon": "key",
        "intro": "What the business owns and uses for years, on the Stock page under Property: rental property (chairs, "
                 "tents, a car, a room — rented out instead of sold) and business equipment (a computer, a fridge, a "
                 "delivery motorbike — used to work). Buying either is recorded in Finance as Property, not as an expense.",
        "terms": [
            {"id": "rental-item", "term": "Property (Stock)",
             "text": "On the Stock page, Property, then Rental property or Business equipment: the name, how many you own, "
                     "when you bought it, what it cost and how many years it will be used. Rental property also asks the "
                     "rent for one item and how it is charged (per hour, per day, per month, or a fixed price per rental). "
                     "The purchase goes to Finance as Property (category Rental property or Equipment), and profit counts "
                     "its cost a little each month of those years (depreciation). Managers and administrators add, change "
                     "and delete property."},
            {"id": "rental-money", "term": "Rental (Finance)",
             "text": "In Finance, the Rental button: choose the item, Income (rent a customer paid) or Expense (repairs, "
                     "fuel, washing, insurance …), and the amount. Rent is saved as Rental income. These entries can be "
                     "changed or deleted in Finance like any other.",
             "example": "50 chairs for 2 days at 500 a day → Income 50,000, note \"50 chairs × 2 days\"."},
            {"id": "rental-breakeven", "term": "Break-even (paid for itself)",
             "text": "An item has paid for itself when the rent it brought in, minus what you spent on it, reaches what it "
                     "cost. After that it earns profit. Managers and administrators get a notification that day.",
             "formula": [r"E = \sum_{j} R_{j} − \sum_{j} X_{j}", r"b = \frac{E}{K} × 100",
                         r"\text{Break-even when } E ≥ K"],
             "where": [(r"R_{j}", "each rent received for the item"), (r"X_{j}", "each expense paid for the item"),
                       (r"E", "what the item has earned"), (r"K", "what the item cost (its purchase)"),
                       (r"b", "the % paid back shown in the Rental property table")],
             "example": "Chairs cost 600,000. Rent received 450,000, repairs 50,000 → earned 400,000 → 67% paid back, "
                        "200,000 to go."},
            {"id": "rental-estimate", "term": "\"About …\" (when it will pay for itself)",
             "text": "A rough date, from what the item has earned per month since you bought it. Busy and quiet seasons "
                     "move it, so treat it as a guide.",
             "formula": [r"\bar{e} = \frac{E}{τ}", r"n = \frac{K − E}{\bar{e}}"],
             "where": [(r"E", "what the item has earned so far"), (r"τ", "full months since it was bought (at least 1)"),
                       (r"\bar{e}", "what it earns a month on average"), (r"K", "what it cost"),
                       (r"n", "months still to go (the payback period left)")],
             "example": "Earned 400,000 in 4 months → 100,000 a month; 200,000 to go → about 2 more months."},
            {"id": "rental-stop", "term": "Stop · Delete",
             "text": "Stop means you no longer rent it out (sold, broken, lost): its history stays and still counts. "
                     "Delete is only for an item added by mistake, with nothing recorded for it in Finance."},
        ],
    },
    {
        "id": "finance", "title": "Finance — money in and out", "icon": "wallet",
        "intro": "Every amount of money that comes in or goes out. Orders, stock purchases and salaries appear here by themselves.",
        "terms": [
            {"id": "income-expense", "term": "Income · Expense · Stock · Property · Owner & loans · Refund · Salary",
             "text": "Income is money received. Expense is money spent to keep the business running: rent, electricity, "
                     "transport, repairs … Stock is goods bought to sell (and the other costs of making goods): not an "
                     "expense, because the goods are still yours — they count as a cost only when they sell. Property is "
                     "something the business owns and uses for years — equipment, or rental property: not an expense "
                     "either, its cost counts a little each month of its life. Owner & loans is money the owner puts in or "
                     "takes out, and money borrowed or paid back: cash, not earnings or costs (loan interest is an expense). "
                     "Refund is money given back to a customer for goods returned (it lowers sales) or back from a supplier "
                     "for goods sent back (it undoes a stock purchase). Salary is money paid to staff. All of them are money "
                     "in or out, so all of them count in cash flow; each counts in profit its own way. Each has a category "
                     "(Rent & utilities, Transport & fuel …) so you can see where money goes."},
            {"id": "net-cash-flow", "term": "Net cash flow",
             "text": "Whether more money came in than went out in the period. It is about cash, not profit: buying a lot of "
                     "stock or equipment makes it negative even though neither is an expense.",
             "formula": [r"NCF = M_{in} − M_{out}"],
             "where": [(r"M_{in}", "all money received in the period (see Money in · Money out)"),
                       (r"M_{out}", "all money paid out in the period"), (r"NCF", "net cash flow; negative means more went out")]},
            {"id": "financing", "term": "Financing: owner investment, loan received, loan repayment, owner withdrawal",
             "text": "Money you put into the business, money you borrow, paying back a loan, and money you take out for "
                     "yourself. They change how much cash the business holds, but they are not income or expenses, so they "
                     "never count in profit or in the burn rate. Record them with these categories (Record income or Record "
                     "expense): Finance shows them as Owner & loans."},
        ],
    },
    {
        "id": "profit", "title": "Profit & loss", "icon": "chart",
        "intro": "Did the business actually make money? Unlike cash, profit counts the cost of stock only when it is sold.",
        "terms": [
            {"id": "cogs", "term": "Cost of goods sold",
             "text": "What the items you sold cost you to buy, at the stock's average cost at the time of each order (see "
                     "Stock → Cost · average cost). Stock you bought but haven't sold is not counted yet, and salaries "
                     "never are: they come in at net profit.",
             "formula": [r"COGS = \sum_{i=1}^{n} q_{i}^{sold} × \bar{c}_{i}"],
             "where": [(r"n", "the products sold in the period"), (r"q_{i}^{sold}", "items of product i sold"),
                       (r"\bar{c}_{i}", "the average cost of product i at the time of each order")],
             "example": "You buy 10 bags at 38,000 and sell 2 at 46,000: cost of goods sold is 2 × 38,000 = 76,000, not 380,000."},
            {"id": "gross-profit", "term": "Gross profit · gross margin",
             "text": "What is left from sales after paying for the goods. The margin is that as a share of sales.",
             "formula": [r"GP = S − COGS", r"GM = \frac{GP}{S} × 100"],
             "where": [(r"S", "sales (revenue) of the period"), (r"COGS", "cost of goods sold"),
                       (r"GP", "gross profit"), (r"GM", "gross margin, in %")],
             "example": "92,000 − 76,000 = 16,000 gross profit, a 17.4% margin"},
            {"id": "running-costs", "term": "Running costs (operating expenses)",
             "text": "Expenses needed to keep the business open: rent, electricity, water, transport, marketing, repairs, "
                     "taxes and fees, loan interest… Stock bought on the Stock page is not included (it becomes cost of "
                     "goods sold when sold), nor property (equipment, rental property), nor financing (loan repayments, owner "
                     "withdrawals). Property counts as depreciation instead: a share each month of its life."},
            {"id": "depreciation", "term": "Depreciation (equipment)",
             "text": "Equipment is used for years, so profit doesn't carry its whole price in the month it is bought: its "
                     "cost is spread evenly over its useful life (straight-line depreciation), starting the month it was "
                     "bought. Cash is different: the money leaves on the day you pay. Add it on the Stock page under Property "
                     "(Business equipment, or Rental property) and say how many years it will be used (3 if you don't).",
             "formula": [r"d = \frac{c}{L}", r"\text{Book value} = c − d × \text{months used}"],
             "where": [(r"c", "what the equipment cost"), (r"L", "its useful life in months"),
                       (r"d", "depreciation a month, a running cost in profit")],
             "example": "A motorbike for 1,800,000 that lasts 36 months: 50,000 a month in profit for 3 years. After "
                        "12 months its book value is 1,800,000 − 600,000 = 1,200,000."},
            {"id": "net-profit", "term": "Net profit · net loss · net margin",
             "text": "What the business earned after everything. A negative result is a net loss.",
             "formula": [r"NP = GP + O − OpEx − W", r"NM = \frac{NP}{S + O} × 100"],
             "where": [(r"GP", "gross profit"), (r"O", "other income (rent received, fees …; not financing)"),
                       (r"OpEx", "running costs (operating expenses)"), (r"W", "salaries"), (r"S", "sales"),
                       (r"NP", "net profit; negative is a net loss"), (r"NM", "net margin, in %")],
             "example": "GP 631,250, O 250,000, OpEx 1,145,000, W 1,290,000 → NP = −1,553,750, a net loss."},
            {"id": "profit-by-product", "term": "Profit by product",
             "text": "For each product: how many were sold, what they sold for, and what is left after their cost. "
                     "Shows which products really earn money."},
            {"id": "cash-vs-profit", "term": "Why cash and profit differ",
             "text": "Cash counts money when it moves; profit counts it when it is earned. Buying stock lowers cash today "
                     "but only lowers profit as the stock is sold. A loan raises cash but is not profit. That is why a "
                     "business can be profitable and still run short of cash, or the other way round."},
        ],
    },
    {
        "id": "loss-capacity", "title": "How much loss can we afford?", "icon": "warn",
        "intro": "A business that loses money keeps running only while its cash covers the losses. So the loss it can afford "
                 "isn't a fixed number: it depends on the cash you hold, what you owe, the safety reserve you keep, and "
                 "how long you give the business to become profitable.",
        "terms": [
            {"id": "cash-on-hand", "term": "Cash on hand",
             "text": "Bank accounts, mobile money and cash in the till, added together. You enter it with Update cash; after "
                     "that the app adds money in and takes off money out as they are recorded. Count and update it about "
                     "once a month so it matches your real balances.",
             "formula": [r"C = C_{0} + M_{in} − M_{out}"],
             "where": [(r"C_{0}", "the cash you counted at your last Update cash"),
                       (r"M_{in}, M_{out}", "money in and out recorded since that count"), (r"C", "cash on hand today")]},
            {"id": "debts", "term": "Debts",
             "text": "Loans and bills you still have to pay. Loans recorded later as Loan received / Loan repayment are "
                     "added or taken off automatically."},
            {"id": "net-cash", "term": "Net cash", "text": "Cash that is really yours to use.",
             "formula": [r"N = C − D"],
             "where": [(r"C", "cash on hand"), (r"D", "debts: loans and unpaid bills"), (r"N", "net cash")]},
            {"id": "cash-reserve", "term": "Safety reserve (minimum cash reserve)",
             "text": "Money kept untouched for emergencies, measured in months of running costs plus salaries. "
                     "3 to 6 months is the usual advice; 3 is the default.",
             "formula": [r"\bar{F} = \frac{1}{n_{m}} \sum_{j=1}^{n_{m}} (X_{j} + W_{j})", r"R = r × \bar{F}"],
             "where": [(r"n_{m}", "the months measured (the last 3 complete months)"),
                       (r"X_{j}, W_{j}", "running costs and salaries paid in month j (cash: equipment and depreciation left out)"),
                       (r"\bar{F}", "average fixed costs a month"), (r"r", "reserve months you chose (3 by default)"),
                       (r"R", "the safety reserve")]},
            {"id": "loss-absorbing-capacity", "term": "Can lose in total (loss-absorbing capacity)",
             "text": "The total the business can lose before it has to touch the reserve.",
             "formula": [r"L = N − R"],
             "where": [(r"N", "net cash"), (r"R", "the safety reserve"), (r"L", "the loss-absorbing capacity")]},
            {"id": "affordable-loss", "term": "Can afford to lose (maximum affordable loss per month)",
             "text": "How much the business can lose each month and still last until the date you expect it to be "
                     "profitable (12 months by default), with the reserve untouched.",
             "formula": [r"A = \frac{\max(L, 0)}{T_{p}}"],
             "where": [(r"L", "the loss-absorbing capacity"), (r"T_{p}", "months you give the business to become profitable (12 by default)"),
                       (r"A", "the maximum affordable loss a month")]},
            {"id": "net-burn-rate", "term": "Losing now (net burn rate)",
             "text": "How much cash the business is really losing each month, averaged over the last 3 complete months "
                     "(the current month isn't finished, so it is left out). Measured in cash because cash is what runs "
                     "out. Owner investment and loans are left out, otherwise borrowing would hide a loss.",
             "formula": [r"B = \frac{1}{n_{m}} \sum_{j=1}^{n_{m}} (Out_{j} − In_{j})"],
             "where": [(r"n_{m}", "the months measured (the last 3 complete months)"),
                       (r"Out_{j}", "cash paid out in month j: stock, costs, salaries"),
                       (r"In_{j}", "cash received in month j, without owner investment and loans"),
                       (r"B", "the net burn rate; negative means the business is gaining cash")]},
            {"id": "headroom", "term": "Within / over the limit (headroom)",
             "text": "The difference between the loss you can afford and the loss you actually have. Within: you could "
                     "lose that much more each month. Over: cut the monthly loss by that much to stay safe. Below the "
                     "safety reserve: net cash has already fallen under the reserve.",
             "formula": [r"H = A − B"],
             "where": [(r"A", "the maximum affordable loss a month"), (r"B", "the net burn rate"),
                       (r"H", "the headroom; negative means over the limit")]},
            {"id": "cash-runway", "term": "Cash lasts about … (cash runway)",
             "text": "How long the cash lasts if nothing changes. 'Reserve reached' is when the cash would fall to the reserve.",
             "formula": [r"\text{Runway} = \frac{N}{B}", r"\text{Reserve reached} = \frac{L}{B}"],
             "where": [(r"N", "net cash"), (r"L", "the loss-absorbing capacity"),
                       (r"B", "the net burn rate (only when B > 0: the business is losing cash)")]},
            {"id": "stock-not-counted", "term": "Why stock isn't counted",
             "text": "Stock only becomes cash when it is sold, and in a hurry it may sell for less than it cost. It is shown "
                     "separately so the figures above stay on the safe side."},
            {"id": "loss-example", "term": "Worked example",
             "text": "Cash on hand 9,200,000, no debts. Running costs and salaries average 2,296,667 a month, so a 3-month "
                     "reserve is 6,890,000. Loss-absorbing capacity: 9,200,000 − 6,890,000 = 2,310,000. Over 12 months that "
                     "is 192,500 a month you can afford to lose. If the business actually loses 914,000 a month, it is "
                     "721,500 over the limit: the cash lasts about 10 months, and the reserve is reached in about 2.5 months.",
             "formula": [r"N = 9,200,000 − 0 = 9,200,000",
                         r"R = 3 × 2,296,667 = 6,890,000",
                         r"L = 9,200,000 − 6,890,000 = 2,310,000",
                         r"A = \frac{2,310,000}{12} = 192,500",
                         r"H = 192,500 − 914,000 = −721,500",
                         r"\text{Runway} = \frac{9,200,000}{914,000} ≈ 10.1 \text{ months}   \text{Reserve reached} = \frac{2,310,000}{914,000} ≈ 2.5 \text{ months}"]},
        ],
    },
    {
        "id": "employees", "title": "Team and salaries", "icon": "people",
        "intro": "Staff, their sign-in accounts and what they are paid.",
        "terms": [
            {"id": "employee-status", "term": "Invited · Active · Inactive · Left",
             "text": "Invited: has a temporary password and hasn't signed in yet. Active: works here and can sign in. "
                     "Inactive: still works here (for example on leave) but can't sign in. Left: no longer works here — "
                     "can't sign in, isn't paid and isn't on the org chart; the people who reported to them move up to "
                     "their manager. Change it with the Status button; a business always keeps at least one active "
                     "administrator."},
            {"id": "monthly-payroll", "term": "Monthly payroll",
             "text": "The total of everyone's monthly salary — what you pay each month if everyone is paid in full."},
            {"id": "pay-salary", "term": "Pay salary · month · bonus",
             "text": "Records a salary payment for one person and one month. The salary is always the team member's monthly "
                     "salary (set on the Team page) and can't be typed in; anything paid on top goes in Bonus. Each person can be paid only once "
                     "per month: if the month is already paid, the button shows Paid ✓ and can't be pressed. It appears in "
                     "Finance as a salary and the team member gets a notification.",
             "formula": [r"\text{paid}_{u} = w_{u} + b_{u}", r"\text{Payroll} = \sum_{u} w_{u}"],
             "where": [(r"w_{u}", "the monthly salary of team member u"), (r"b_{u}", "the bonus (0 if none)"),
                       (r"u", "each team member still working here")]},
        ],
    },
    {
        "id": "org-chart", "title": "Org chart", "icon": "org",
        "intro": "The business in the middle: its partners above it, and below it who reports to whom (from the team member list).",
        "terms": [
            {"id": "partners", "term": "Business partners",
             "text": "People and companies the business works with but who aren't staff: suppliers, customers, investors, "
                     "banks or lenders, partner businesses. They are drawn above the business. Administrators add them "
                     "on the Partners page (or Add partner here) and click a partner to change or remove it. They don't "
                     "sign in. Pick one as the customer of an order, and they get an email as the order moves on."},
            {"id": "reports-to", "term": "Reports to (manager)",
             "text": "The person someone works under. Managers and administrators change it with the link under each "
                     "person. Someone who reports to nobody is at the top of the chart; new team members start there."},
            {"id": "team", "term": "Team · largest team",
             "text": "A person's team is everyone who reports to them. Someone can't report to a person in their own team, "
                     "because that would make a loop."},
        ],
    },
    {
        "id": "documents", "title": "Documentation", "icon": "folder",
        "intro": "Contracts, licences, policies and other papers, each shared only with the people who should see it.",
        "terms": [
            {"id": "document-who", "term": "Who can see a document",
             "text": "Chosen when it is uploaded. Everyone: the whole team. Managers: managers and administrators. "
                     "Administrators only. One person: that team member and everyone with a higher role than theirs — "
                     "for example a contract with a cashier (Staff) is seen by the cashier, managers and administrators, "
                     "but not by other staff. A team member without a sign-in counts as Staff. Administrators see every document."},
            {"id": "document-upload", "term": "Uploading and changing",
             "text": "Managers and administrators upload. A manager can share with Everyone, Managers or one team member who "
                     "isn't an administrator; administrators can choose anything. Administrators can rename, re-share or "
                     "delete any document, a manager only the ones they uploaded. The person a document is for gets a "
                     "notification and an email."},
            {"id": "document-files", "term": "Files",
             "text": "PDF, pictures (PNG, JPG, WebP), Word, Excel, CSV or text, up to 3 MB each. PDFs, pictures and text "
                     "open in the browser; Word and Excel files download."},
        ],
    },
    {
        "id": "reports", "title": "Reports, logo and profile picture", "icon": "chart",
        "intro": "Reports turn your records into files to print, send to an accountant or a bank, or keep. Settings "
                 "puts your own logo and contact details on them.",
        "terms": [
            {"id": "reports-download", "term": "Reports (PDF and Excel)",
             "text": "Reports → choose a report and a period → PDF (to read and print) or Excel (to work with the "
                     "numbers: amounts are real numbers, so they add up in Excel). Managers get Orders, Stock valuation "
                     "and Rentals; administrators also get Profit and loss, Cash flow, Salaries and the Full financial "
                     "report. The numbers are the same as on the Dashboard, Finance and Stock pages for the same dates."},
            {"id": "reports-header", "term": "What is printed at the top",
             "text": "Your logo (or CountWell One's), the business name, its @username, your contact details and tax "
                     "number from Settings, the report and its period, when it was made and by whom."},
            {"id": "business-logo", "term": "Your logo (Settings)",
             "text": "Managers and administrators upload the business's logo in Settings (PNG, JPEG or WebP, up to "
                     "4 MB). It replaces CountWell One's logo in the title bar, on the sign-in page once someone types your "
                     "business username, and on reports. Remove it to go back to CountWell One's."},
            {"id": "profile-picture", "term": "Profile picture",
             "text": "Everyone sets their own: your name at the top right → Profile. It is cut to a square and "
                     "only people of your business can see it. Without one, your initials are shown."},
        ],
    },
    {
        "id": "notifications", "title": "Notifications", "icon": "bell",
        "intro": "The bell at the top. Alerts appear by themselves; click one to open the page it is about.",
        "terms": [
            {"id": "alert-low-stock", "term": "Running low",
             "text": "Sent to managers and administrators when a product falls below its minimum level — once per restock, so it doesn't repeat. Administrators also get it by email."},
            {"id": "alert-work-report", "term": "Your work report is due",
             "text": "Everyone except administrators sends the daily and weekly reports chosen for them (Reports → Work reports). If yours isn't sent, an email and a notification come at 10 PM in your time zone (set it in Profile). You can type the answers or send photos or PDFs."},
            {"id": "alert-salaries", "term": "Salaries still to pay",
             "text": "From the 25th of the month, administrators are reminded of anyone not yet paid for the month."},
            {"id": "alert-salary-paid", "term": "Your salary was paid",
             "text": "Sent to the team member when their salary is recorded, with an email showing the salary, bonus and total paid."},
            {"id": "alert-seen", "term": "… has seen your order / purchase",
             "text": "Sent to the person who recorded something when an administrator ticks its eye."},
            {"id": "emails", "term": "Emails",
             "text": "Important alerts are also emailed, and every email you get also appears here as a notification. "
                     "Emails are sent for: your sign-in details when your account is created; a new temporary password; "
                     "a password reset link (the link is only in the email); your password being changed; your salary "
                     "being paid. Administrators also get: a product needing buying; the return on investment reaching "
                     "25%, 50%, 75% and 100%; and the platform switching the business off or back on. "
                     "Passwords and reset links are never shown in notifications."},
            {"id": "alert-roi", "term": "Return on investment reached",
             "text": "Sent to administrators the first time the profit made since the start reaches 25%, 50%, 75% and "
                     "100% of the money the owners put in (income recorded as Owner investment). At 100% the investment "
                     "has paid for itself. Each one is sent once.",
             "formula": [r"ROI = \frac{\sum NP}{I} × 100"],
             "where": [(r"\sum NP", "net profit since the business started"),
                       (r"I", "money the owners put in (recorded as Owner investment)"), (r"ROI", "return on investment, in %")],
             "example": "45,000,000 invested and 11,250,000 net profit so far → 25%"},
            {"id": "delete-notification", "term": "Deleting notifications",
             "text": "Use the bin on a notification, or Delete read to clear everything already read. A deleted alert "
                     "doesn't come back: a product that is still low won't alert you again until it is restocked and runs low again."},
        ],
    },
]
