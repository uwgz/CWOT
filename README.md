# CountWellOne

**Know where your money goes, in your business and your life.**

CountWellOne is a money app built with Flask. It has three parts:

| Part | Who it's for | Address |
|---|---|---|
| **CountWell Business** | Shops, wholesalers and small businesses: sales, stock, profit, salaries, team | `/firm/login`, then `/<business>/…` |
| **CountWell Personal** | One person's own money: accounts, loans, property, savings goal, journal | `/private/login`, then `/<username>/…` |
| **Platform** | The CountWellOne team: businesses, subscriptions, personal accounts | `/altar/…` |

The landing page (`/`), `/about` and the sign-in chooser (`/signin`) are shared by all three.

A CountWell Personal username is made from the email when the platform creates the account: `jean.habimana@gmail.com`
becomes `/jean.habimana/dashboard`. If it is taken, CountWellOne tries other forms of the name (`habimana.jean`,
`jn.habimana`, `jean.hbmn` …), never numbers; the platform can also type one. Personal usernames always have a
dot and business usernames never do, so the two kinds of address can't be confused. A username in an address gives
no access: someone else's address opens your own page. 

---

## Contents

- [Run it on your computer](#run-it-on-your-computer)
- [Deploy on Vercel](#deploy-on-vercel)
- [Security](#security)
- [CountWell Business](#countwell-business)
- [CountWell Personal](#countwell-personal)
- [Platform](#platform)
- [Without internet](#without-internet)
- [Languages](#languages)
- [Commands](#commands)
- [Project structure](#project-structure)
- [Styling](#styling)

---

## Run it on your computer

You need **Python 3.10+** (3.12 recommended).

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS / Linux: cp .env.example .env
flask init-db
flask run
```

Then open <http://127.0.0.1:5000>.

In `.env`, fill in at least:

- `PLATFORM_ADMIN_EMAIL` and `PLATFORM_ADMIN_PASSWORD`
- the `MAIL_*` settings, because every sign-in sends a 6-digit code by email

Check that email works with `flask test-email you@gmail.com`.

> **Tip:** if `MAIL_SERVER` is empty and the app runs in debug mode, the code is shown on the page instead.

**First steps**

1. Sign in to the platform at `/altar/login`.
2. Create a business and pick its currency. Its administrator gets an email to sign in.
3. Create CountWell Personal accounts on the platform's **Personal** page.

**Tests**

```bash
pytest
```

---

## Deploy on Vercel

Vercel runs the app from `wsgi.py` and serves `public/` (CSS, JS, images) from its CDN. `vercel.json` holds the settings and the daily scheduled jobs.

### 1. Create a database

Create a free **PostgreSQL** database on [Neon](https://neon.tech) or [Supabase](https://supabase.com), or use Vercel's **Storage** tab. Copy the connection string.

> SQLite does **not** work on Vercel: its files are lost.

### 2. Push to GitHub

`.gitignore` already keeps `.env`, `instance/` and other local files out.

### 3. Import the project in Vercel

**Add New → Project**, then pick the repository. No build settings are needed.

### 4. Add environment variables

Go to **Project → Settings → Environment Variables** and add:

| Name | Value |
|---|---|
| `SECRET_KEY` | A long random string (see below) |
| `DATABASE_URL` | The PostgreSQL connection string |
| `APP_URL` | `https://your-project.vercel.app` |
| `PLATFORM_ADMIN_EMAIL` | The first platform administrator's email |
| `PLATFORM_ADMIN_PASSWORD` | Their first password |
| `MAIL_SERVER`, `MAIL_PORT` | e.g. `smtp.gmail.com`, `587` |
| `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM` | Your email account (Gmail: use an app password) |
| `CRON_SECRET` | A long random string |
| `GEMINI_API_KEY` | Optional. Flora answers typed questions with Google Gemini's free tier: aistudio.google.com → **Get API key**. Empty: she answers from her list and passes the rest to you. (`GEMINI_MODEL` optional) |
| Contact, prices, social media | Not in `.env`: set in the platform, **Settings** |

Make a random string with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

### 5. Create the tables

Run this once from your computer, pointing at the new database:

```powershell
# Windows PowerShell
$env:DATABASE_URL="postgresql://..."; flask init-db
```

```bash
# macOS / Linux
DATABASE_URL="postgresql://..." flask init-db
```

The tables are also made by the first visit after a deploy. The app expects an **empty** database: it doesn't convert
tables made by an older version. If the log says *"The database is from an older version"*, empty it (Neon → SQL
Editor) and open the site again:

```sql
DROP SCHEMA public CASCADE; CREATE SCHEMA public;
```

This deletes everything in that database.

### 6. Deploy

Open `/altar/login` and sign in as the platform administrator. Change the password, then remove `PLATFORM_ADMIN_PASSWORD` from Vercel.

### Good to know

- Uploads are limited to 4 MB (PDFs in Personal: 3 MB each).
- Two scheduled jobs run once a day:
    - `/altar/cron/subscriptions` switches off unpaid businesses and sends reminders.
    - `/private/cron/inactivity` warns inactive Personal users.
- The app runs in Frankfurt (`"regions": ["fra1"]` in `vercel.json`), next to the Neon database
  (`eu-central-1`): every database question is then a short trip. If the database ever moves, change it to match.
- With `CRON_SECRET` set on Vercel, the daily work (subscriptions, quote of the day) runs only in Vercel's daily job,
  never inside a visitor's page.
- Work-report reminders (10 PM in each person's time zone): call `/altar/cron/reports` every hour with
  `Authorization: Bearer <CRON_SECRET>` (Vercel Pro, or a free service such as cron-job.org). Without it they
  are also sent when pages are opened after 10 PM, so they may come late on quiet evenings. Once the hourly call is
  set up, add `REPORT_CRON=1` so pages never do it.
- Other hosts work too: `gunicorn wsgi:app` with `FLASK_CONFIG=production`.

### Files: Vercel Blob

Logos, profile pictures, documents, work-report attachments, audit photos and signatures are kept only in
[Vercel Blob](https://vercel.com/docs/vercel-blob), never in the database. The database keeps only each file's
address, so it stays small and fast (`app/utils/blobstore.py`).

1. Vercel → **Storage** → your Blob store → **Connect** it to the project (all environments). Vercel adds
   `BLOB_STORE_ID` and `BLOB_READ_WRITE_TOKEN` by itself. Off Vercel, copy both into `.env`.
2. Add `BLOB_ACCESS` = `public` or `private`: exactly how the store was created (it can't change later).
3. Redeploy. The same two values go in `.env` on your computer: without them, saving a file shows
   "Files can't be saved right now".

- Public store: logos load straight from Vercel's network. Every other file still opens through the app, which
  checks who is asking first, and every address has a random part nobody can guess.
- Private store: every file opens through the app (a little slower, and nothing is readable without the app).
- Files of deleted records are removed from Blob by the daily job (or `flask blob-cleanup`).
- Files are never kept in the database: if Blob can't be reached, saving a file fails with a clear message (nothing
  half-saved), and the rest of the app keeps working.

---

## Desktop app (Windows)

CountWellOne for Windows lives in `desktop/`: a WebView2 window, a React + Fluent UI app, and this server's JSON
API (`/api/v1`, `app/routes/api/`). It is built in parts — see [desktop/README.md](desktop/README.md). After
updating the server, open the site once (the first visit makes the `api_tokens` table).

## Security

| Protection | Details |
|---|---|
| **Email code at every sign-in** | After the right password, a 6-digit code is emailed. Valid 10 minutes, used once, 5 tries. |
| **Auto sign-out** | After 60 minutes without activity — business, CountWell Personal and platform alike. You come back to the same page after signing in again. |
| **Password lock** | 5 wrong passwords lock the account for 15 minutes. |
| **Password reset** | Reset links work once, for 60 minutes. |
| **Forms and cookies** | CSRF protection on every form; secure, HTTP-only cookies; security headers. |
| **Limits per computer** | One computer can try at most 30 sign-ins and 30 codes in 10 minutes, ask for 20 password resets an hour, and send 120 public survey forms in 10 minutes. Then it sees "Too many tries" until the period ends. Counted in the database (table `rate_hits`, addresses hashed); `RATE_LIMITS=0` switches it off. |
| **Password changed → other devices signed out** | Changing a password (Settings, a reset link, or an administrator resetting it) signs that person out everywhere else. |
| **Same answer, same time** | A wrong username and a wrong password get the same message and take as long, so nobody can find out who has an account. |
| **Content-Security-Policy** | Enforced: no other site can show CountWellOne in a frame, no plugins, forms only post to CountWellOne. Watched (report-only): where scripts, styles and pictures come from — what it would block is written to the log as "CSP would block …". |

---

## CountWell Business

| Page | What it does |
|---|---|
| **Dashboard** | Sales, profit, money in and out, stock alerts |
| **Sales** | Record sales with several items, paid in full or part paid (at most 25% later); stock and finance update automatically |
| **Stock** | Buy stock, set prices and minimum levels, manage locations, and the **Rentals** table |
| **Finance** | Income, expenses, salaries, rental money, profit and loss |
| **Reports** | Profit and loss, cash flow, sales, stock valuation, salaries, rentals: PDF and Excel, with your logo |
| **Employees** | Staff, their sign-in accounts, salary payments |
| **Org chart** | Who reports to whom, and the business partners |
| **Documents** | Contracts, licences, policies: each shared with everyone, managers, administrators only, or one person |
| **Notes** | Plain-language help for every page |
| **Notifications** | Low stock, salaries to pay, stock to move, and more |

### Addresses

People sign in at `/firm/login`. After that, every page is under the business username:

| Page | Address |
|---|---|
| Dashboard | `/onetransport/dashboard/` |
| Stock | `/onetransport/stock/` |
| Settings | `/onetransport/dashboard/settings/` |

- Opening another business's address takes you to the same page of your own business. Nothing from the other business is shown.
- Old `/firm/stock/…` links (for example in emails) still work and open your business's page.
- Business usernames can't be words the site uses itself, such as `about`, `signin` or `static`.

### Documents

Managers and administrators upload files (PDF, pictures, Word, Excel, CSV or text, up to 3 MB) and choose who can see each one:

| Who can see it | Who that is |
|---|---|
| Everyone | The whole team |
| Managers | Managers and administrators |
| Administrators only | Administrators |
| One person | That employee and everyone with a higher role (a contract with a cashier: the cashier, managers and admins, not other staff). No sign-in counts as Staff. |

Administrators see everything. Files are stored in the database, because Vercel keeps no uploaded files. Someone who isn't allowed to see a document gets "not found", so they can't tell it exists. The person a document is for gets a notification and an email.

### Rentals

Some things are rented out, not sold: chairs, tents, a car, a room. There is no separate page:

| Where | What |
|---|---|
| **Stock → Add rental** (managers, admins) | The item, how many you own, rent for one item (per hour, per day, per month, or fixed per rental) and what it cost |
| **Stock → Rentals table** | Each item's rent received, expenses, earned, and how much of its cost has come back |
| **Finance → Rental** (admins) | Pick the item, **Income** (rent received) or **Expense** (repairs, fuel …), and the amount |

- Rent is saved as **Rental income**. A purchase paid by the business is an **Equipment** expense. Profit includes all of them.
- **Break-even:** an item has paid for itself when *rent received − its expenses ≥ what it cost*. The table shows the % paid back and a rough date ("about March 2027") from what it earns per month. Managers and administrators get a notification the day it pays for itself.
- **Stop** keeps an item's history when you no longer rent it out. **Delete** only works for an item with nothing recorded.

### Reports

**Reports** (managers and administrators) makes a PDF or an Excel file for a period (this month, last month, this year, all time or chosen dates).

| Report | Who | What |
|---|---|---|
| Profit and loss | Admins | S, COGS, gross profit, other income, running costs, salaries, net profit, margins; profit by product |
| Cash flow | Admins | Money in and out by category, financing included; net cash flow |
| Sales | Managers, admins | Every sale and the totals; sales by customer |
| Stock valuation | Managers, admins | Items in stock today at weighted average cost |
| Salaries | Admins | Salary payments (salary, bonus, total) and the monthly payroll |
| Rentals | Managers, admins | Each rental item's rent, expenses, earned and % paid back |
| Full financial report | Admins | All of them in one file |

Every page carries the business's logo, name, @username and contact details (Settings), and who made the report and when. PDFs are drawn with reportlab (DejaVu Sans font, in `app/assets/fonts`), Excel files with openpyxl; both draw the same data (`app/routes/business/reports/data.py`), so they always agree.

### Audits

Surveys → Audits (administrators only). Someone the owner trusts checks the business on their behalf, the way a
stock audit is done:

- **Stock count**: every product in the chosen locations, ideally a *blind count* (the auditor doesn't see what the
  app expects). Counted − books = the difference, valued at the product's average cost.
- **Cash count**: till, safe, mobile money and bank, compared with the cash Finance expects.
- **Receipts and invoices**: the latest sales and purchases (30 days): seen, missing or wrong.
- **Items for rent** (count and condition) and **questions** on how things are run (yes / no / not applicable).

What the books say is saved when the audit is made, so sales during the visit don't change the comparison. The
audit is a **job** with its own 10-character code, given to one auditor when it is made or later. Auditors are team members
with the **Auditor** role (only administrators give it): they sign in like everyone else, see only **Audit jobs**
(`/<business>/audit-jobs/`) and the bell, and are told when a job is given to them. They see the open jobs but can
pick only the ones given to them (a job given to nobody yet can't be picked); a job is then theirs until they send it. They work on a phone or a
laptop (saved as they go, photos for any line, or a count sheet printed on paper), then sign on the screen and send
it, which locks it. No link or access code is ever shared, and auditors can't use the desktop app. Administrators are told, see the differences, download a signed PDF or an Excel file,
and can **correct stock** to what was counted: each difference becomes an "audit" stock movement; missing stock is
added to the cost of goods sold (shrinkage), stock found extra comes in at its average cost.

### Logo, contact details and profile pictures

- **Settings** is open to managers and administrators: the logo and the contact details printed on reports. The currency stays for administrators.
- The logo replaces CountWellOne's in the title bar, on the sign-in page (after the business username) and on reports.
- Everyone sets a **profile picture** from the menu under their name.
- Pictures are checked and re-saved with Pillow (logos at most 600 px, PNG; profile pictures 256 × 256, JPEG) and stored in the database, because Vercel keeps no files.

### Paid or pending sales

A sale is **paid in full** or **part paid**: at most 25% of its total may be paid later, and only by a named customer. The sale counts in sales and profit on its date; Finance counts only the money received. **Receive** on the sale records later payments (as Sales income, source `sale_payment`). The Sales page lists who still owes what, and the Sales report has a *Waiting for payment* sheet.

### Equipment and depreciation

An expense in the category **Equipment** (or a rental item's purchase) asks how many months it will be used (36 by default). Profit carries its cost evenly over those months (straight-line depreciation, `app/routes/business/finance/depreciation.py`); cash leaves on the day it is paid. The Profit and loss report lists each item's depreciation and book value.

### Error pages

Every error (400, 401, 403, 404, 405, 408, 409, 410, 413, 415, 422, 429, 500, 502, 503, 504, and an expired form) has its own page saying what happened and what to do next, inside the app when signed in, on the sign-in card otherwise, and as JSON for requests that ask for JSON. Redirects such as 302 are not errors: the browser simply opens the next page.

### How the figures are worked out

Every formula is in **Notes → Formula trees**: each figure from the top down to what is typed in. Two rules worth knowing:

- **Cost of goods sold uses the weighted average cost** of the stock (`app/routes/business/stock/costing.py`, an IAS 2 method), not the latest purchase price, so *Σ purchases = COGS + stock value* always holds. A corrected or back-dated purchase re-costs the sales after it.
- **Amounts are 64-bit whole numbers** of the smallest unit (francs, cents): no rounding errors and no limit a business will reach. CountWell Personal amounts are stored as whole cents too (`app/models/types.py`).

### Currency

Each business works in one currency (RWF, USD, KES, EUR …). Currencies with cents take up to 2 decimals (12.50 USD). RWF, UGX and BIF are whole numbers. Amounts are stored as whole numbers of the smallest unit (cents, or francs), so totals never have rounding errors. See `app/utils/money.py`.

1. The platform picks the currency when it creates the business.
2. The administrator opens **Settings** and confirms it, or changes it, before recording anything. Until then, everyone sees a reminder at the top of each page.
3. After that, or as soon as anyone records a sale, purchase, money entry or salary, the currency is locked.

### Roles

| Role | Can do |
|---|---|
| **View only** | Org chart, Notes, Notifications |
| **Staff** | + record sales, view stock, move stock between locations |
| **Manager** | + Dashboard, Employees, buy stock, set prices, manage locations |
| **Administrator** | Everything, including Finance, salaries and Settings |

### Stock locations

Each business names its own locations, such as *Shelf A*, *Back store* or *Fridge*. One product can be in several locations, and one location can hold many products.

- **Buying:** new stock always arrives in **Bulk H/W (Hallway)**. Managers get a notification to move it to its place.
- **Selling:** stock is taken from the location with the fewest items first.
  *Example:* with 10 in A, 35 in B and 400 in C, selling 100 takes **10 from A, 35 from B, 55 from C**.
- **Moving:** use the **Move** button. Moving to a location that already has the product is a **refill**.
- **Bulk H/W** can't be renamed or removed. A location that still holds stock can't be removed.

---

## CountWell Personal

A private money manager for one person. Accounts are created by the platform; nobody signs up alone.

- Accounts in any currency
- Income and expenses
- Loans
- Property and documents
- A savings goal
- A private journal

The platform never sees anyone's amounts. A personal account pays a monthly subscription like a business (see Subscription rules below).

### AI suggests

A paid feature (Platform → Personal → AI suggests → Free month / Pay; businesses: Businesses → Features). Price:
Platform → Settings → *AI suggests, a month*. The page, `/<username>/ai`, says what to do to reach the goal or, with
no goal, to be on solid ground. Before the first suggestions the person agrees to the terms at `/ai-terms`.

**Python counts, the AI only writes.** Every number comes from `app/insights/` (plain Python, tested in
`tests/personal/test_insights*.py`):

| File | What it does |
|---|---|
| `stats.py` | median, trimmed mean, percentiles, Theil–Sen trend, modified z-score (MAD), block bootstrap |
| `personal.py` | the facts (pace with a range, cash cushion, savings rate, goal date, what each cut changes) and the suggestions, ranked |
| `wording.py` | built-in sentences; asks Gemini for sentences with `{placeholders}` only; refuses any answer with a digit of its own |
| `gather.py` / `service.py` | reads one person's rows; keeps Gemini's words (`insight_texts`) so it is asked again only when the suggestions change |

Gemini gets only the worked-out numbers, each with what it is. Never names, transactions or accounts: a person's name
goes as "(a person's name)" and is written in afterwards.

**CountWell Business** has the same page at `/<business>/ai` (menu: *AI suggests*, only while the business has the
feature). Managers and administrators see the suggestions of the branch they are in; an administrator agrees to the
terms once for the company and its branches. `app/insights/business.py` reuses the Finance page's profit formulas
(`finance/profit.py`) over the last 90 days: break-even sales, products sold below cost, price tests (a price rise of x
pays while sales fall less than x ÷ (margin + x)), discounts, dead stock and overstock, reorder points
(sold a day × delivery days + 1.65 × σ × √delivery days; each product's delivery time is set on the page), running
costs growing faster than sales, salaries against gross profit, returns. Tests: `tests/business/test_insights*.py`.

Everything the Business page knows comes from one class, **`BusinessAnalysis`** in
`app/insights/business_analysis.py`: it reads only the fields it needs from Orders, Partners, Stock, Manufacture,
Finance and Employees, plus three dates (first sale, first stock, today in the business's time zone), and has one
method per area (`dates`, `sales`, `margins`, `stock`, `costs`, `team`, `waste`, `profit`, `report`). Its money rules
are the Finance page's own (`finance/rules.py`, `finance/depreciation.py`), and `check_against_finance()` proves it.
Try it on your own data:

```bash
flask ai-analyse onetransport                    # the main branch
flask ai-analyse onetransport --branch nyamata   # a branch
flask ai-analyse onetransport --today 2027-01-15 # as if it were another day
```

It prints the inputs it read, every number, a ✓/✗ check against the Finance page, and the suggestions (built-in
wording; nothing goes to any AI). Profit suggestions start after 30 days of sales.
The same, and more (every product, every stock line, month by month), is on the page: AI suggests → **View full
analysis** (`/<business>/ai/<code>`: a new random 10-letter code each time, like audit documents; nothing
is saved, the numbers are worked out each time it opens, in a new tab; sign-in protects it, not the code). `--show-ai` prints exactly what Gemini would be sent.

**Gemini is off by default**: Platform → Settings → AI suggests → *Gemini writes the wording*. Off, the pages use
CountWellOne's own sentences and nothing is sent; on, it also needs `AI_SUGGESTS_SEND` and `GEMINI_API_KEY`.

**Expenses paid ahead** (Finance → Record expense → *Covers (months)*, *First month it covers*): rent paid in December
for January–April counts 40,000 in each of those months in profit, like equipment's depreciation; cash still goes out
the day it is paid.

`AI_SUGGESTS_SEND` decides whether Gemini is used at all: empty = built-in sentences; `free-testing` = the free tier
(Google may read and keep what is sent, so only while nobody real uses it); `paid` = a key from a Google Cloud project
with billing on. **Switch to `paid` before the first real customer**: the terms at `/ai-terms` promise paid terms.

---

## Platform

- **Businesses:** create them, switch them off or on, reset an administrator's password.
- **Delete a business:** the 🗑 button removes the business and all its data for good: sales, stock, money, salaries, employees, sign-in accounts and subscription payments. You must type its username and your own platform password. Its administrators get an email. To keep the data, use **Switch off** instead.
- **Subscriptions:** businesses **and** CountWell Personal accounts pay. Record payments by hand (cash, mobile money …) for 1, 3, 6 or 12 months. Every payment shows who recorded it.
- **Personal:** create CountWell Personal accounts, record their payments, and switch them off or on.

### Subscription rules (businesses and personal accounts alike)

| | Business | Personal |
|---|---|---|
| Monthly fee (USD) | Platform → Settings, default 9.99 | Platform → Settings, default 4.99 |
| First month | Free | Free |
| From the 25th | Reminder if next month isn't paid (email + notification) | Same |
| 1st of an unpaid month | Switched off: nobody can sign in, data kept | Switched off: can't sign in, data kept |
| A payment for this month | Switches it back on | Same |

Fees are in the currency set in Platform → Settings (USD by default), whatever currency a business or person keeps their own money in. Payments can have cents (7.50), and they are stored in cents like every other amount. The person sees their subscription and payments under **Settings → Billing**.

## Without internet

CountWellOne can be added to a phone's home screen (browser menu → **Add to Home Screen** / **Install app**) and keeps
working when the connection drops.

| | Opens offline | Can be recorded offline |
|---|---|---|
| Business (`/<business>/…`) | pages opened before (Dashboard, Sales, Stock, Finance are kept automatically) | sales (staff and up), income and expenses (admins) |
| Personal (`/<username>/…`) | pages opened before (Dashboard, Transactions kept automatically) | transactions |
| Platform (`/altar/…`) | nothing: an offline screen | nothing |

- A record made offline is kept on the device (the outbox) and shown in a bar at the bottom: *N waiting to send*.
- When the internet is back it is sent to the same address as the normal form, with a device-made id
  (`X-Offline-Id`). The server checks it like any other entry; if a rule refuses it (not enough stock, a missing
  note …) it stays on the device under *needs attention* with the reason.
- The same id is never saved twice (`offline_receipts`, saved in the same commit as the record).
- Signing out forgets the kept pages; records not sent yet stay and are sent the next time that person signs in.
- The first visit must be online. iPhones may clear a home-screen app's data if it isn't opened for weeks.

Files: `public/sw.js` (service worker), `public/static/js/offline.js` (bar, outbox, sending),
`app/utils/offline.py` (server side), `app/routes/pwa.py` (manifests, icons, `/offline`), `templates/_offline.html`.

## Languages

CountWellOne is English inside — code, data, database, logs — and English is the default. People can switch the
pages to **Français** with the globe button (top bar, sign-in pages, landing
page). Like day / night mode, the choice belongs to the device: it is kept in a cookie (`lang`, one year), signed
in or not, and stays until it is changed there. Nothing is stored in the database.

- Words written in the templates are translated automatically (`AutoTranslate` in `app/utils/i18n.py`); text from
  Python goes through `_("…")`. Names, notes and everything people type are never translated.
- Translations live in `app/translations/fr.json`, `rw.json`, `sw.json` — `{"English": "translation"}`, with
  `{placeholders}` for sentences that carry a number or a name. Anything missing simply stays English.
- `python tools/i18n_strings.py --missing fr` lists the texts French doesn't have yet.
- Every page of the business, personal and platform sides is translated, with the landing page and the messages
  shown after an action. Emails stay in English (the person receiving them may not have chosen a language).
- Translations were written for CountWellOne and should be checked by a native speaker.

### The pictures on the landing page

The front page (`app/templates/landing.html`, styles in `public/static/css/landing.css`) shows CountWellOne only
through screenshots of the app itself, in `public/static/img/landing/` as WebP: `d-…` large screens (1600 × 1000),
`p-…` phones (600 × 1298), `personal-…` CountWell Personal. The sample business in them is One Transport LTD
(@onetransport). When a page changes, take a new screenshot with the same name and size; the page draws the
browser, Windows window, MacBook and phone around it.

---

## Commands

| Command | What it does |
|---|---|
| `flask init-db` | Create the tables in an empty database and the platform administrator (safe to repeat) |
| `flask platform-admin --email you@example.com` | Create a platform administrator or reset a password |
| `flask create-business "Name" --email owner@example.com --currency RWF` | Create a business and its administrator |
| `flask create-user <business> <username> --name "Full Name" --email them@example.com` | Add a person to a business |
| `flask test-email you@example.com` | Check the email settings |
| `flask check-subscriptions` | Run the daily subscription check by hand |
| `flask personal-inactivity` | Run the daily Personal inactivity check by hand |
| `flask blob-check` | Check Vercel Blob: save, read and delete a small test file |
| `flask blob-cleanup` | Remove files nothing points to any more from Vercel Blob (also runs every day) |

---

## Project structure

```text
countwell/
├── wsgi.py              Entry point (Vercel, gunicorn, flask run)
├── config.py            Settings; secrets come from environment variables
├── vercel.json          Vercel settings and daily jobs
├── app/
│   ├── __init__.py      create_app()
│   ├── cli.py           flask commands
│   ├── models/          Database tables (shared ones at the top)
│   │   ├── business/    Business tables: user.py, sales.py, stock.py …
│   │   └── personal/    CountWell Personal tables: user.py, finance.py, journal.py …
│   ├── routes/          One folder per page: routes, forms, services
│   │   ├── business/    Business pages (sales/, stock/, finance/ …)
│   │   ├── personal/    CountWell Personal pages (accounts/, loans/ …: endpoints personal.accounts.index …)
│   │   └── platform/    Platform pages (business/accounts.py, personal/accounts.py)
│   ├── templates/       HTML pages (shared ones at the top)
│   │   ├── business/    Business pages
│   │   ├── personal/    CountWell Personal pages
│   │   └── platform/    Platform pages
│   ├── assets/          Tailwind source and email logo
│   └── utils/           Security, email, permissions, helpers
├── public/static/       CSS, JavaScript and images
├── tests/               pytest suite: business/, personal/, shared tests at the top
└── tools/               CSS build script
```

---

## Styling

Pages use **Tailwind CSS**. The built files `public/static/css/app.css` (business, platform, sign-in) and `public/static/css/personal.css` (CountWell Personal) are included, so Python alone runs the app.

After changing styles, rebuild it (requires Node.js):

```bash
npm install
npm run build:css
```
