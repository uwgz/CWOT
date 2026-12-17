# CountWell One for Windows

A Windows app for CountWell Business, built from four layers:

| Layer | What it does | Where |
|---|---|---|
| **WebView2** | The native window: taskbar icon, size and place remembered, one window at a time, links open in your browser | `host/` (C#, .NET 10, WinForms) |
| **React** | The app itself: sign-in, pages, what is loaded, what is typed | `app/src/` (React 19, TypeScript, Vite) |
| **Fluent UI** | Microsoft's building blocks: buttons, fields, menus, tables, cards — looks like Windows 11, light and dark | `@fluentui/react-components` v9 |
| **Server** | The data and the rules: the same CountWell One as the website, through its JSON API | `app/routes/api/` in the Flask app (`/api/v1/…`) |

The app is **online**: it works on the same data as the website, at the same time. Nothing is kept on the
computer except the sign-in (a token) and the window's size.

## The parts

The desktop app is built in parts; every page of the business is now in the app (nothing opens on the website). Everything the app does goes through the website's own forms and rules (`app/routes/api/bridge.py`), so both always agree. Every page shows what it showed last time
the moment it opens (kept on the computer, cleared at sign-out), then the fresh figures a moment later. Right after
signing in, every page the person may open is loaded in the background (a few at a time), and again every 5 minutes
while the window is in sight, so even the first visit to a page is instant. Saving always goes straight to the website.
Nothing needs a manual Refresh: after anything is saved, the page on screen loads again at once and the others in the
background; the page on screen also loads again quietly every minute, and when the window comes back to the front.

| Part | What | Status |
|---|---|---|
| **1. Foundation** | Windows window, sign-in (business, username + password, emailed code), temporary password, the frame (pages on the left, business and account on top, messages and notifications counts), **Dashboard** (its links open the app's pages), **Profile** (picture, time zone) and **Change password** | ✅ |
| 2. Sales | Figures, every sale (search, under/over priced), waiting for payment, top customers and products, **Record sale**, **Receive payment**, open a sale (items, payments), **edit / delete a sale**, **remove a payment**, the seen eye | ✅ |
| 3. Stock | Figures, waiting in Bulk H/W, items and where they are, movements, locations, moves, purchases, rentals, **Buy stock** (also from a row), **Move**, **Price** (with the calculator), **Minimum**, **remove a product**, **locations** (add, rename, remove, print labels), purchases (**edit / delete**, **photos**, **QR codes** with print, the seen eye). **Rentals** (add, edit, stop / restart, delete) | ✅ |
| 4. Finance | Periods, figures, loss we can afford (with *see how it's calculated*), profit & loss (*how this works*), profit by product, money in/out by category, transactions, **Record income / expense**, **Pay salary**, **Rental** money, **edit / delete entries**, **edit / undo salary payments**, the seen eye, arrows to Sales / Stock. **Cash position** | ✅ |
| 5. Messages, Notifications | **Messages** (Everyone and one-to-one, replies, delete, seen ticks, new messages every few seconds; administrators: chat colours and background photo), **Notifications** (open, read, delete, read all, delete read) | ✅ |
| 5b. Punch | Clock in/out (in Reports → Punch, and the clock-in reminder: once a day, or covering the app until clocked in when Settings requires it) — Windows notifications still to come | ✅ (notifications to come) |
| 6. Employees, Org chart | **Employees** (figures, everyone with contact, salary, access, last seen and status, staff by job, recent salary payments; **Add employee** with the sign-in details shown once, **Edit / Delete**, **Pay**, **Status**, **Username**, **Time zone**, **Reset password**) and **Org chart** (partners, who reports to whom; **Reports to**, **Add / Edit / Remove partner**) | ✅ |
| 7. Reports | **Business reports** (Generate report and Download your data: PDF or Excel, saved to Downloads), **Work reports** (fill in with answers or photos and PDFs, read them, who sent theirs, the questions, days and who fills each one), **Trackers** (the website's own table, saved as you type), **Punch** (clock in and out, the last 14 days, everyone's clock-ins for administrators) | ✅ |
| 8. Documents, Notes | **Documents** (upload, open PDFs and pictures in the app, download, rename, who can see it, delete) and **Notes** (every section with its formulas and formula trees, search, print, the quote of the day and your own quotes; administrators: the loss numbers) | ✅ |
| 9. Surveys, Settings | **Surveys** (write the questions with every answer kind and list rows, preview, copy link / WhatsApp, close / open again, new link, the answers added up, answers table with delete, Excel) and **Audits** for administrators (new audit, link and access code, count sheet, what the auditor found next to the books, photos and signature, correct stock line by line or all at once and undo, PDF / Excel). **Settings** (logo, contact details, link preview, business colours with preview, time zone, clock in, currency; administrators: approve owners with password and emailed code, decline, remove). Nothing opens on the website any more | ✅ |
| 11. Working offline | Businesses the platform admin sets to **online and offline**: one person at a time (an administrator, or a manager an administrator allows on Employees) chooses **Work offline** in the account menu. Every page is loaded first; what they record (sales, payments, stock, money, salaries, edits) is kept on the computer and listed under *Waiting to send*; things needing the internet (new employees, passwords, owners, surveys, files) wait. Meanwhile everyone else only views (buttons greyed, a message says why); messages, notifications, clock in and their own profile still work. **Back online** asks the website first (an administrator may have ended the session in Settings — then nothing is sent), sends each record through the website's own rules, lists what was refused, and opens the business again (`desktop/app/src/offline.ts`, `app/utils/offline_lock.py`) | ✅ |
| 10. Installing | Installers and automatic updates (Velopack), from a private GitHub repository through the website, behind 16-character download codes the platform administrator makes (Platform → Downloads). Signing: ready, switched off until there is a certificate | ✅ (signing to come) |

## Build it

You need, on a Windows computer: [Node.js 20+](https://nodejs.org) and the [.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0).

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build.ps1
```

The app is then in `desktop\out\` — open `CountWellOne.exe`. To share it, zip the `out` folder (part 7 makes a
real installer). Windows 10 and 11 already have WebView2; if a computer doesn't, the app offers to download it.

```
out\
├── CountWellOne.exe      the program (small: .NET isn't packed inside it)
├── CountWellOne.dll …    the window's own parts, appsettings.json
├── app\                  the screens (React + Fluent UI, under 1 MB)
└── runtime\              .NET 10 (~100 MB), so it works on any PC
```

`CountWellOne.exe` uses `runtime\` when it is there, else a .NET 10 installed on the computer. Build with
`-NoRuntime` to leave the folder out (then each PC needs the free ".NET 10 Desktop Runtime").

**Without a Windows computer:** push to GitHub. The **Desktop app** workflow (`.github/workflows/desktop.yml`)
builds it; download it from the run's page under *Artifacts*.

## Where it connects

`desktop/host/appsettings.json` (next to `CountWellOne.exe` once built):

```json
{ "ApiBase": "https://countwell.vercel.app", "DevUrl": "", "DevTools": false }
```

On the server, the app's address must be allowed — it is by default:

```
DESKTOP_ORIGINS=https://countwell.desktop
```

## Work on it

```powershell
# 1. CountWell One on your computer (the Flask app), as usual
flask run

# 2. The React app with live reload, in a normal browser at http://localhost:5173
cd desktop\app
copy .env.example .env          # VITE_API_BASE=http://127.0.0.1:5000
npm install
npm run dev
```

To see it inside the Windows window while you work: set `"DevUrl": "http://localhost:5173"` and `"DevTools": true`
in `host\appsettings.json`, then `dotnet run --project desktop\host`. (The development server already allows
`http://localhost:5173` in `DESKTOP_ORIGINS`.)

## How it stays safe

- **Same sign-in as the website:** business, username and password, then the 6-digit code from the email.
  5 wrong passwords lock the account; the per-computer limits apply too.
- **A token, not a cookie.** The app keeps a random token (only its hash is on the server, table `api_tokens`).
  It stops working when you sign out, after **60 minutes without activity** (like the website), after 30 days
  in any case, when the password changes, or when the account or the business is switched off.
- **Website cookies never work on the API**, and only the app's own address may call it (CORS), so other websites
  can't use it.
- **Same roles, same data:** the API uses the website's rules — a staff member doesn't get the Dashboard,
  managers see no money figures, one business never sees another's data.
- **The window shows only the app.** Any other address opens in your browser. The app's page may only load its
  own files and talk to CountWell One (Content-Security-Policy).

## Files

```
desktop/
├── build.ps1                 builds everything into out\
├── app/                      React + Fluent UI
│   ├── index.html, vite.config.ts, package.json
│   ├── public/countwell.svg
│   └── src/
│       ├── main.tsx, App.tsx      start; signed in or not
│       ├── api.ts                 calls to /api/v1 with the token; the answers' shapes
│       ├── host.ts                the Windows window: where CountWell One is, open links outside
│       ├── session.ts             60 minutes without activity; keep-alive while you work
│       ├── theme.ts, app.css      Fluent themes in CountWell One's blue; layout
│       ├── auth/                  Sign in, Choose your own password
│       ├── shell/                 the frame: top bar, pages on the left
│       ├── pages/                 Dashboard, Sales, Stock, Finance, Messages, Notifications (+ their pop-ups)
│       └── components/            the chart, the business logo
└── host/                     the Windows window (C#)
    ├── CountWellOne.csproj, Program.cs, MainForm.cs
    ├── HostSettings.cs, appsettings.json, WindowPlacement.cs
    └── app.ico
```


## Installers, updates and download codes

**The easy way (on GitHub, no Windows computer needed):** tag a version and push the tag —
`git tag v1.0.0` then `git push origin v1.0.0`. The workflow *Desktop app* (`.github/workflows/desktop.yml`) builds
both installers and publishes them as the release `v1.0.0` of this repository, with its own token. Or, by hand on a
Windows computer:

```powershell
$env:COUNTWELL_DESKTOP_REPO = "https://github.com/OWNER/REPOSITORY"   # private repository for the releases
$env:GITHUB_TOKEN = "…"                                               # can write its releases (this window only)
powershell -ExecutionPolicy Bypass -File desktop\build.ps1 -Release 1.0.0 -Publish
```

This builds two installers (Velopack) and uploads them, with the update packages, as the GitHub release `v1.0.0`:

| File | What it is |
|---|---|
| `CountWellOne-win-Setup.exe` | Small. Installs for the person signed in to Windows (no administrator password) and downloads .NET 10 and WebView2 only if the computer lacks them |
| `CountWellOne-offline-Setup.exe` | Everything inside (.NET too): for a computer with weak or no internet |
| `cwo.exe` | A copy of `CountWellOne-win-Setup.exe`: the file people get from the website's download page |

**A paid feature.** The desktop app is the *Desktop app* feature, and working offline the *Offline work* feature
(it needs the Desktop app), each paid by the month on top of the subscription, on its own dates from the day it was
bought (`DESKTOP_MONTHLY_FEE`, `OFFLINE_MONTHLY_FEE`; the first month is free; app/utils/features.py). Platform →
Businesses turns them on. Without the Desktop app a business can't sign in to the app (except someone in the middle
of working offline, to send their work back), and its download codes stop working.

**Downloading.** People don't get GitHub links or type codes. The platform administrator agrees a number of
computers with a business (Businesses → Desktop app, or Platform → Downloads): that many codes are made, nobody sees
them whole. The business's administrator gives each code to one person, for good (Settings → Desktop app; they need
one too). That person has *Download for Windows* in their account menu (`https://<website>/firm/download`, signed in), and only
people with a code may sign in to the app. The website fetches the files from the private repository with its own
token, set on the website (Vercel → Environment variables), never in a file: `DESKTOP_REPO` = `OWNER/REPOSITORY` and
`GITHUB_TOKEN` = a fine-grained token with *read* access to its contents.

**Updates.** An installed app asks `https://<website>/desktop/updates` a minute after it opens and every six hours.
A newer version downloads in the background (only what changed when it can), and the app shows *CountWell One
1.0.1 is ready — Restart to update*. Each app stays on its channel (the small one or the offline one). Version numbers
must go up with each release. Data (sign-in, pages kept on the computer, offline work) is in
`%LocalAppData%\CountWell One` and is kept through updates and reinstalls.

**Signing.** Not signed yet, so Windows shows "Windows protected your PC" the first time (More info → Run anyway).
With a code-signing certificate, add `--signParams "…"` to the two `vpk pack` lines in `build.ps1`.
