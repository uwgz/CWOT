"""Application settings. Values come from environment variables (see .env.example)."""
import os
from datetime import timedelta

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

DEV_SECRET = "dev-only-change-me"
ON_VERCEL = bool(os.environ.get("VERCEL"))      # Vercel sets VERCEL=1 on its servers


def _database_url():
    """DATABASE_URL (or POSTGRES_URL, which Vercel's Postgres integrations set). Empty: SQLite, for your computer only."""
    url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if not url:
        return "sqlite:///" + os.path.join(BASE_DIR, "instance", "countwell.db")
    # Hosts hand out "postgres://" or "postgresql://"; CountWellOne talks to PostgreSQL with psycopg 3, so name that driver.
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            url = "postgresql+psycopg://" + url[len(old):]
    return url


# ---------------------------------------------------------------- CountWell Personal
# the default base currency until a person chooses one
PERSONAL_BASE_CURRENCY = "CAD"
# How much of each currency one Canadian dollar buys (used to add up accounts in different currencies)
CAD_TO_OTHERS = {
    "CAD": 1.0,
    "RWF": 1033.55,
    "USD": 0.71,
    "EUR": 0.62,
    "GBP": 0.53,
    "JPY": 114.66,
    "AUD": 1.02,
    "INR": 67.44,
    "NGN": 972.11,
    "KES": 91.15,
}
# currencies a business can work in: picked at creation, confirmed once in Settings, then fixed
BUSINESS_CURRENCIES = {
    "RWF": "Rwandan franc", "USD": "US dollar", "EUR": "Euro", "GBP": "British pound", "KES": "Kenyan shilling",
    "UGX": "Ugandan shilling", "TZS": "Tanzanian shilling", "BIF": "Burundian franc", "CDF": "Congolese franc",
    "ETB": "Ethiopian birr", "ZAR": "South African rand", "NGN": "Nigerian naira", "GHS": "Ghanaian cedi",
    "XOF": "West African CFA franc", "XAF": "Central African CFA franc", "MAD": "Moroccan dirham",
    "EGP": "Egyptian pound", "AED": "UAE dirham", "INR": "Indian rupee", "CNY": "Chinese yuan", "JPY": "Japanese yen",
    "CAD": "Canadian dollar", "AUD": "Australian dollar", "CHF": "Swiss franc",
}
IDLE_TIMEOUT = 60 * 60                  # seconds without activity before anyone (business, personal, platform) is signed out
PERSONAL_INVITE_DAYS = 30               # how long the "choose your password" link of a new account (or an heir) works
# Where each part of CountWellOne lives on the site. The landing page (/), /about and the sign-in chooser (/signin) are shared.
BUSINESS_PREFIX = "/firm"               # a business: only the first sign-in step, /firm/login (which business?)
# then everything is under the business's username (/kigaliretail/dashboard/); /firm/… links redirect there
WORKSPACE_PREFIX = "/<biz:biz>"
PERSONAL_PREFIX = "/private"            # CountWell Personal: the first sign-in step, /private/login, /private/forgot-password …
# Once signed in, a person works under their own username (always with a dot): /jean.habimana/dashboard …
PERSONAL_WORKSPACE = "/<person:person>"
PLATFORM_PREFIX = "/altar"              # the platform (the people who run CountWellOne): /altar/login, /altar/subscriptions …


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", DEV_SECRET)
    PAYMENT_DETAILS_KEY = os.environ.get("PAYMENT_DETAILS_KEY")   # optional: the key for payment details (else SECRET_KEY)
    # one device per person (app/utils/one_device.py)
    ONE_DEVICE = True
    SQLALCHEMY_DATABASE_URI = _database_url()
    # files live in Vercel Blob (app/utils/blobstore.py); BLOB_ACCESS must match the store
    BLOB_READ_WRITE_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
    BLOB_STORE_ID = os.environ.get("BLOB_STORE_ID", "")
    # desktop installers and updates: a private GitHub repository's releases (app/routes/downloads.py); set in Vercel
    DESKTOP_REPO = os.environ.get("DESKTOP_REPO", "")
    GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
    BLOB_ACCESS = os.environ.get("BLOB_ACCESS", "public")
    FILE_STORE = os.environ.get("FILE_STORE", "")      # "memory": only for the tests (files vanish when the app stops)
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}   # survive idle cloud databases
    PERF_SLOW_MS = int(os.environ.get("PERF_SLOW_MS") or 1000)   # pages slower than this go to the log (app/utils/perf.py)
    PERF_LOG = os.environ.get("PERF_LOG", "")                    # "all": every page to the log

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)

    # Biggest request accepted: CountWell Personal PDFs and photos. Vercel refuses requests over 4.5 MB anyway.
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024

    DEFAULT_CURRENCY = os.environ.get("DEFAULT_CURRENCY", "RWF")
    # the platform administrator, created by `flask init-db` or the first platform sign-in; the password is only
    # used to create the account (then hashed), so it can be removed afterwards
    PLATFORM_ADMIN_EMAIL = os.environ.get("PLATFORM_ADMIN_EMAIL", "")
    PLATFORM_ADMIN_PASSWORD = os.environ.get("PLATFORM_ADMIN_PASSWORD", "")
    # security questions for a forgotten platform password (/altar/recover): on only when all five are set
    PLATFORM_ADMIN_FIRST_NAME = os.environ.get("PLATFORM_ADMIN_FIRST_NAME", "")
    PLATFORM_ADMIN_LAST_NAME = os.environ.get("PLATFORM_ADMIN_LAST_NAME", "")
    PLATFORM_ADMIN_DOB = os.environ.get("PLATFORM_ADMIN_DOB", "")                # DD-MM-YYYY
    PLATFORM_ADMIN_FAV_COUNTRY = os.environ.get("PLATFORM_ADMIN_FAV_COUNTRY", "")
    PLATFORM_ADMIN_NICKNAME = os.environ.get("PLATFORM_ADMIN_NICKNAME", "")

    # Email (sign-in details, password resets, alerts). Gmail: use an "app password", not your normal one.
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    # Flora with Gemini (app/flora_ai.py); empty: off. Set in Vercel only
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "")
    # AI suggests may send its numbers to Gemini for wording only when this says so:
    #   ""              never (built-in sentences)
    #   "free-testing"  the free tier (Google may keep what is sent): only while nobody real uses it
    #   "paid"          a billed Google Cloud key (what is sent isn't used)
    AI_SUGGESTS_SEND = os.environ.get("AI_SUGGESTS_SEND", "").strip().lower()
    AI_SUGGESTS_MODEL = os.environ.get("AI_SUGGESTS_MODEL", "")     # optional: else flora_ai.MODELS, in order
    AI_SUGGESTS_GEMINI = ""    # Platform → Settings → AI suggests: "on" lets Gemini word the suggestions; "" (off): never
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))           # 587 = STARTTLS, 465 = SSL
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_FROM = os.environ.get("MAIL_FROM", "") or os.environ.get("MAIL_USERNAME", "")
    MAIL_FROM_NAME = os.environ.get("MAIL_FROM_NAME", "CountWellOne")
    # Send in the background so pages don't wait for Gmail. Not on Vercel: work after the answer may be stopped.
    MAIL_ASYNC = not ON_VERCEL
    # Address of the app, for links in emails sent outside a page request (e.g. from `flask` commands)
    APP_URL = os.environ.get("APP_URL", "http://127.0.0.1:5000")
    PASSWORD_RESET_MINUTES = 60  # how long a "reset your password" link works

    # contact details, prices and social pages: set only in Platform → Settings, no defaults (empty: not shown /
    # "ask us")
    CONTACT_EMAIL = CONTACT_PHONE = CONTACT_ADDRESS = CONTACT_HOURS = ""
    ABOUT_COMPANY = ""         # what Flora says about who made CountWellOne (Platform → Settings; never in a file)
    SOCIAL_FACEBOOK = SOCIAL_INSTAGRAM = SOCIAL_X = SOCIAL_LINKEDIN = SOCIAL_YOUTUBE = SOCIAL_TIKTOK = ""
    SUBSCRIPTION_CURRENCY = SUBSCRIPTION_MONTHLY_FEE = PERSONAL_SUBSCRIPTION_MONTHLY_FEE = ""
    DESKTOP_MONTHLY_FEE = OFFLINE_MONTHLY_FEE = BRANCH_MONTHLY_FEE = ""
    SUBSCRIPTION_GRACE_DAY = 5       # a business whose month isn't paid is switched off on this day of the month
    SUBSCRIPTION_REMINDER_DAY = 25   # from this day, remind businesses that haven't paid for next month
    # the daily work: Vercel's daily job when CRON_SECRET is set, else the first page of the day
    SUBSCRIPTION_AUTO_CHECK = not (os.environ.get("VERCEL") and os.environ.get("CRON_SECRET"))
    # 10 PM work-report reminders: checked on page requests, unless /altar/cron/reports runs hourly (REPORT_CRON=1)
    REPORT_REMINDERS = not os.environ.get("REPORT_CRON")
    DAILY_QUOTES = True              # the quote of the day to everyone in every business, once a day (email + notification)

    MAX_FAILED_LOGINS = 5      # wrong passwords in a row before the account is locked
    LOCKOUT_MINUTES = 15       # how long the lock lasts
    LOGIN_CODE_MINUTES = 10    # how long the 6-digit sign-in code sent by email works
    LOGIN_CODE_TRIES = 5       # wrong codes before the person has to sign in again
    LOGIN_CODE_RESEND_SECONDS = 60   # wait before "Send a new code" works again
    IDLE_TIMEOUT = IDLE_TIMEOUT      # (the module setting above, here so the pages can show it)
    # addresses allowed to call /api/v1 from a browser engine (add http://localhost:5173 for `npm run dev`)
    DESKTOP_ORIGINS = tuple(o.strip() for o in os.environ.get("DESKTOP_ORIGINS", "https://countwell.desktop").split(",")
                            if o.strip())
    # Per-visitor limits on sign-ins, codes, password resets and public forms (app/utils/ratelimit.py)
    RATE_LIMITS = os.environ.get("RATE_LIMITS", "1") != "0"


class DevelopmentConfig(Config):
    DEBUG = True
    DESKTOP_ORIGINS = Config.DESKTOP_ORIGINS + ("http://localhost:5173",)   # `npm run dev` in desktop/app
    TEMPLATES_AUTO_RELOAD = True


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret"
    # TEST_DATABASE_URL runs the tests on PostgreSQL, like production ({worker}: one database per pytest-xdist
    # worker, e.g. postgresql+psycopg://postgres@/t{worker}?host=/tmp/pg&port=5544). Without it: SQLite in memory.
    SQLALCHEMY_DATABASE_URI = (os.environ.get("TEST_DATABASE_URL", "")
                               .replace("{worker}", str(int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:] or 0) + 1))
                               or "sqlite://")
    FILE_STORE = "memory"                               # files go through the Blob code, kept in memory
    WTF_CSRF_ENABLED = False
    MAIL_SERVER = ""           # never really send: emails are kept in app.extensions["mail_outbox"]
    GEMINI_API_KEY = ""        # (tests that need the AI set it and replace flora_ai._post)
    AI_SUGGESTS_SEND = ""
    MAIL_ASYNC = False
    SUBSCRIPTION_AUTO_CHECK = False   # tests run the check themselves, with a chosen date
    AUTO_SCHEMA = False               # tests make their own tables
    RATE_LIMITS = False               # tests that check the limits switch them on themselves
    DAILY_QUOTES = False              # tests send it themselves (it would add a notification to every test)
    PLATFORM_ADMIN_EMAIL = "platform@example.com"
    PLATFORM_ADMIN_PASSWORD = "Platform-Test-123"
    PLATFORM_ADMIN_FIRST_NAME = "Jean"
    PLATFORM_ADMIN_LAST_NAME = "Habimana"
    PLATFORM_ADMIN_DOB = "05-03-1990"
    PLATFORM_ADMIN_FAV_COUNTRY = "Ghana"
    PLATFORM_ADMIN_NICKNAME = "Jojo"
    CONTACT_EMAIL = ""                # (messages go to PLATFORM_ADMIN_EMAIL)
    # Fixed here so your own .env never changes what the tests expect
    SUBSCRIPTION_CURRENCY = "USD"
    SUBSCRIPTION_MONTHLY_FEE = "10"
    PERSONAL_SUBSCRIPTION_MONTHLY_FEE = "5"
    DESKTOP_MONTHLY_FEE = "5"
    OFFLINE_MONTHLY_FEE = "3"
    DEFAULT_CURRENCY = "RWF"
    CONTACT_PHONE = ""
    SOCIAL_FACEBOOK = "https://facebook.com/example"      # (tests: one page set, the others not)
    SOCIAL_INSTAGRAM = SOCIAL_X = SOCIAL_LINKEDIN = SOCIAL_YOUTUBE = SOCIAL_TIKTOK = ""
    ONE_DEVICE = False                # tests sign the same person in on many "devices"; test_one_device switches it on


class ProductionConfig(Config):
    SESSION_COOKIE_SECURE = True      # the sign-in cookie only travels over https


def config_name():
    """FLASK_CONFIG, else production on Vercel and development on your computer."""
    return os.environ.get("FLASK_CONFIG") or ("production" if ON_VERCEL else "development")


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
