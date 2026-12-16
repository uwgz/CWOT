"""Command-line tools:  flask init-db | platform-admin | create-business | create-user | test-email |
check-subscriptions | send-quotes | personal-inactivity"""
import click

from app.extensions import db
from app.models import Business, Role


def _print_login(business, user, password):
    click.echo("")
    click.secho(f"  Business:            {business.name}", bold=True)
    click.echo(f"  Username:            {user.username}  ({user.role_label})")
    click.echo(f"  Temporary password:  {password}")
    click.echo("  (They will be asked to choose a new password at first sign-in.)")


def _add_person(business, username, full_name, role, job_title, email=None):
    """User account + matching employee record. Returns (user, temporary password)."""
    from datetime import date

    from app.models import Employee, User
    from app.utils.security import generate_temp_password

    password = generate_temp_password()
    user = User.create(business, username, full_name, password, role=role, email=email)
    first, _, last = full_name.partition(" ")
    db.session.add(Employee(business_id=business.id, user_id=user.id, first_name=first, last_name=last or "-",
                            email=email, job_title=job_title, start_date=date.today()))
    return user, password


def _ensure_platform_admin(app):
    from app.models import PlatformAdmin

    admin = PlatformAdmin.ensure(app.config.get("PLATFORM_ADMIN_EMAIL"), app.config.get("PLATFORM_ADMIN_PASSWORD"))
    db.session.commit()
    if admin:
        click.echo(f"Platform administrator: {admin.email} (sign in at /altar/login)")


def retrying_if_the_connection_drops(step):
    """Run a step of `flask init-db`, once more on a fresh connection if a cloud database drops it."""
    from sqlalchemy.exc import OperationalError

    try:
        return step()
    except OperationalError:
        db.session.rollback()
        db.engine.dispose()
        click.echo("The database connection dropped; trying that step again…")
        return step()


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Create missing tables, columns and indexes. Safe to run again."""
        from app.utils.schema import add_missing_columns, add_missing_indexes

        retrying_if_the_connection_drops(db.create_all)
        for name in retrying_if_the_connection_drops(add_missing_columns):
            click.echo(f"Added column {name}")
        for name in retrying_if_the_connection_drops(add_missing_indexes):
            click.echo(f"Added index {name}")
        _ensure_platform_admin(app)
        click.echo("Database is up to date.")

    @app.cli.command("blob-check")
    def blob_check_command():
        """Check Vercel Blob: save a tiny test file, read it back, then delete it."""
        from app.utils import blobstore

        click.echo(f"Mode: {blobstore.mode()}  ·  access: {blobstore.access()}")
        if blobstore.mode() != "blob":
            raise click.ClickException("Vercel Blob isn't set up: put BLOB_READ_WRITE_TOKEN and BLOB_STORE_ID in .env.")
        try:
            url = blobstore.put("checks", b"CountWell One blob check", "text/plain")
            click.echo(f"1. Saved   {url}")
            ok = blobstore.get(url) == b"CountWell One blob check"
            click.echo("2. Read    " + ("the same bytes came back" if ok else "DIFFERENT bytes came back"))
            blobstore.delete([url])
            click.echo("3. Deleted the test file")
        except blobstore.BlobError as e:
            raise click.ClickException(str(e)) from e
        if not ok:
            raise click.ClickException("Blob answered, but the file read back was different.")
        refs = blobstore.referenced()
        click.echo(f"Vercel Blob works. Files the database points to in Blob: {len(refs)}.")

    @app.cli.command("blob-cleanup")
    def blob_cleanup_command():
        """Remove files from Vercel Blob that nothing points to any more (also runs once a day)."""
        from app.utils import blobstore

        click.echo(f"{blobstore.cleanup()} unused files removed from Vercel Blob.")

    @app.cli.command("fx-refresh")
    def fx_refresh_command():
        """Fetch today's exchange rates for CountWell Personal now (the daily cron does it by itself)."""
        from app.utils import fx

        n = fx.refresh(app)
        click.echo(f"{n} exchange rates saved." if n else "The rates could not be fetched; yesterday's stay in use.")

    @app.cli.command("check-subscriptions")
    def check_subscriptions_command():
        """Switch off businesses and CountWell Personal accounts whose month isn't paid, and send reminders
        (also runs by itself once a day)."""
        from app.routes.platform.subscriptions import check_subscriptions

        people = []
        off = check_subscriptions(personal_out=people)
        db.session.commit()
        click.echo("Businesses switched off: " + (", ".join(b.name for b in off) if off else "none") + ". "
                   "Personal accounts switched off: " + (", ".join(p.name for p in people) if people else "none") + ". "
                   "Reminders sent where due.")

    @app.cli.command("send-quotes")
    def send_quotes_command():
        """Send today's quote of the day to everyone in every business (email + notification). Also runs by itself
        once a day; running it again the same day sends nothing more."""
        from app.routes.business.notifications.services import daily_quote_alerts

        sent = daily_quote_alerts()
        db.session.commit()
        click.echo(f"Quote of the day sent to {sent} people." if sent else "Already sent today (or nobody to send to).")

    @app.cli.command("test-email")
    @click.argument("to")
    def test_email(to):
        """Send a test email to TO, to check the MAIL_* settings in .env (e.g. Gmail)."""
        from app.utils.mail import send_email

        cfg = app.config
        if not cfg.get("MAIL_SERVER"):
            raise click.ClickException("MAIL_SERVER is empty in .env, so email is switched off.")
        click.echo(f"Sending through {cfg['MAIL_SERVER']}:{cfg['MAIL_PORT']} as {cfg.get('MAIL_USERNAME')} …")
        result = send_email(to, "CountWell One: email works", wait=True, tone="success", title="Email is working",
                        intro="If you can read this, CountWell One can send sign-in details, password reset links and alerts.",
                        rows=[("Server", f"{cfg['MAIL_SERVER']}:{cfg['MAIL_PORT']}"), ("Sent from", cfg.get("MAIL_FROM") or "")],
                        button=("Open CountWell One", "/signin"), note="This is a test email sent with: flask test-email")
        if result["sent"]:
            click.secho(f"Sent to {to}. Check the inbox (and Spam).", fg="green")
        else:
            raise click.ClickException(f"Could not send: {result['reason']}")

    @app.cli.command("platform-admin")
    @click.option("--email", required=True, help="Email used to sign in at /altar/login.")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def platform_admin_command(email, password):
        """Create a platform administrator, or set a new password for an existing one."""
        from app.models import PlatformAdmin
        from app.utils.security import password_problems

        problems = password_problems(password)
        if problems:
            raise click.ClickException("Use " + ", ".join(problems) + ".")
        admin = PlatformAdmin.query.filter_by(email=email.strip().lower()).first()
        if admin is None:
            admin = PlatformAdmin.ensure(email, password)
            click.secho(f"Platform administrator {admin.email} created.", fg="green")
        else:
            admin.set_password(password)
            admin.failed_logins, admin.locked_until = 0, None
            click.secho(f"New password set for {admin.email}.", fg="green")
        db.session.commit()

    @app.cli.command("create-business")
    @click.argument("name")
    @click.option("--admin", "admin_username", default="admin", show_default=True, help="Username for the first administrator.")
    @click.option("--admin-name", default="Administrator", show_default=True, help="Full name of the administrator.")
    @click.option("--email", required=True, help="Administrator email (needed to sign in: the code goes there).")
    @click.option("--username", "business_username", default=None,
                  help="One word people type to sign in (default: the name without spaces, e.g. onetransport).")
    @click.option("--currency", default="RWF", show_default=True,
                  help="e.g. RWF, USD, KES. The administrator confirms it (or changes it once) in Settings.")
    def create_business(name, admin_username, admin_name, email, business_username, currency):
        """Create a new independent business with its first administrator. NAME can have spaces: "One Transport"."""
        try:
            business = Business.create(name, username=business_username, currency=currency.upper())
            user, password = _add_person(business, admin_username, admin_name, Role.ADMIN, "Owner", email=email)
        except ValueError as exc:
            db.session.rollback()
            raise click.ClickException(str(exc))
        db.session.commit()
        click.secho(f"Created business '{business.name}' ({business.currency}).", fg="green")
        _print_login(business, user, password)
        click.echo(f"Pages: /{business.username}/ — the administrator confirms the currency in Settings first.")

    @app.cli.command("create-user")
    @click.argument("business_username")
    @click.argument("username")
    @click.option("--name", "full_name", required=True, help="Full name.")
    @click.option("--role", type=click.Choice(list(Role.LEVELS)), default=Role.STAFF, show_default=True)
    @click.option("--job", "job_title", default="Staff", show_default=True)
    @click.option("--email", required=True, help="Their email (needed to sign in: the code goes there).")
    def create_user(business_username, username, full_name, role, job_title, email):
        """Add a user (and employee record) to an existing business, e.g. flask create-user onetransport marie.u --name "Marie U"."""
        business = Business.find(business_username)
        if not business:
            raise click.ClickException(f"No business with the username '{business_username}'.")
        try:
            user, password = _add_person(business, username, full_name, role, job_title, email=email)
        except ValueError as exc:
            db.session.rollback()
            raise click.ClickException(str(exc))
        db.session.commit()
        _print_login(business, user, password)

    @app.cli.command("personal-inactivity")
    def personal_inactivity_command():
        """Warn CountWell Personal users who stopped logging in, and email their heir after 2 years (run once a day)."""
        from app.routes.personal.settings.services import run_inactivity_check

        with app.test_request_context(base_url=app.config.get("APP_URL") or "http://localhost"):   # for its links
            warned, told = run_inactivity_check()
        click.echo(f"Warned {warned} people; told {told} heirs.")


    @app.cli.command("ai-analyse")
    @click.argument("username")
    @click.option("--branch", default=None, help="A branch's short name (its slug), e.g. nyamata. Default: the main one.")
    @click.option("--today", default=None, help="Pretend today is this date (YYYY-MM-DD). Default: the business's today.")
    @click.option("--show-ai", is_flag=True, help="Also print exactly what Gemini would be sent (nothing is sent).")
    def ai_analyse(username, branch, today, show_ai):
        """AI suggests for one business, worked out here and printed: its inputs, every number, a check against the
        Finance page, and the suggestions (built-in wording; nothing is sent to any AI). USERNAME: e.g. onetransport."""
        from datetime import date as _date

        from app.insights import wording
        from app.insights.business_analysis import BusinessAnalysis

        business = Business.find(username)
        if business is None:
            raise click.ClickException(f"No active business with the username {username!r}.")
        if branch:
            found = Business.query.filter_by(parent_id=business.id, branch_slug=branch.strip().lower()).first()
            if found is None:
                raise click.ClickException(f"{business.name} has no branch {branch!r}.")
            business = found
        a = BusinessAnalysis.from_database(business, _date.fromisoformat(today) if today else None)
        cur = a.currency

        from app.utils.money import decimals as _decimals
        places = _decimals(cur)

        def money(v):          # RWF has no cents: 0 RWF, never 0.00 RWF
            return f"{v:,.0f} {cur}" if abs(v) >= 100 or not places else f"{v:,.{places}f} {cur}"

        def title(text):
            click.echo("\n" + click.style(text, bold=True))

        d = a.dates()
        title(f"{business.name}{' · ' + business.branch_name if business.branch_name else ''} — {cur}")
        click.echo(f"  today {d['today']} · first sale {d['first_sale']} · first stock {d['first_stock']} · "
                   f"first record {d['first_record']}")
        click.echo(f"  days of sales {d['days_of_sales']} · window {d['window_start']} → {d['today']} "
                   f"({d['window_days']} days)")
        title("Inputs read")
        click.echo(f"  orders {len(a.orders)} · returns {len(a.returns)} · partners {a.customer_count} · products "
                   f"{len(a.items)} · stock movements {len(a.movements)} · spoiled runs {len(a.spoiled_runs)} · "
                   f"money entries {len(a.money)} · team members {len(a.employees)} · salary payments {len(a.salaries_paid)}")
        s = a.sales()
        title("Sales (window)")
        click.echo(f"  {money(s['sales'])} in {s['orders']} orders · refunds {money(s['refunds'])} · average order "
                   f"{money(s['average_order'])} · returning customers {s['returning_customers']}")
        title("Products (window): sold · sales · cost · margin")
        for sku, m in sorted(a.margins().items(), key=lambda kv: -kv[1]["sales"])[:15]:
            name = a.items[sku].name if sku in a.items else sku
            margin = f"{m['margin']:.1f}%" if m["margin"] is not None else "—"
            click.echo(f"  {name[:28]:28} {m['sold']:>6} · {money(m['sales']):>16} · {money(m['cost']):>16} · {margin}")
        title("Stock: in stock · days in stock · sold a day · days left")
        for sku, st in sorted(a.stock().items(), key=lambda kv: -(kv[1]["value"] or 0))[:15]:
            left = f"{st['days_left']:.0f}" if st["days_left"] else "—"
            click.echo(f"  {st['name'][:28]:28} {st['in_stock']:>6} · {st['days_in_stock'] or '—':>4} · "
                       f"{st['sold_per_day']:.2f} · {left}")
        c = a.costs()
        title("Running costs (window, Finance rules)")
        for cat, amount in sorted(c["running"].items(), key=lambda kv: -kv[1]):
            click.echo(f"  {cat:32} {money(amount)}")
        click.echo(f"  other income {money(c['other_income'])} · salaries paid {money(c['salaries_paid'])}")
        t = a.team()
        title("Team")
        click.echo(f"  {t['employees']} team members · {money(t['payroll_month'])} a month")
        for period, owed, paid in t["periods"]:
            click.echo(f"  {period}: owed {money(owed)} · paid {money(paid)}")
        w = a.waste()
        if w["spoiled"]:
            click.echo(f"  spoiled {w['spoiled']} items · {money(w['cost'])}")
        p = a.profit()["per_month"]
        title("Per month")
        click.echo("  " + " · ".join(f"{k} {money(v)}" for k, v in p.items()))
        title("Check against the Finance page (same window)")
        ok = True
        for what, mine, theirs, same in a.check_against_finance(business.id):
            ok &= same
            click.echo(f"  {'✓' if same else '✗'} {what:20} here {money(mine):>18} · Finance {money(theirs):>18}")
        if not ok:
            click.echo(click.style("  A difference above is a bug: the suggestions can't be trusted until it is fixed.",
                                   fg="red"))
        r = a.report()
        title(f"Suggestions ({r.level})")
        for act in r.ordered():
            words = wording.built_in(act)
            names = wording.local_names(act)
            click.echo(f"  [{act.level}] " + wording.fill(words["title"], names, r.facts, cur))
            click.echo("      " + wording.fill(words["text"], names, r.facts, cur))
        if show_ai:
            import json as _json
            ask = wording.request_for_ai(r.ordered(), r.facts, cur, "en", "business", wording.BUSINESS_SUMMARY_FACTS)
            title("What Gemini would be sent (only when AI_SUGGESTS_SEND allows it; nothing was sent now)")
            click.echo(_json.dumps(ask, ensure_ascii=False, indent=2))
            title("With these instructions")
            click.echo(wording.INSTRUCTIONS.replace("{language}", ask["language"]))
