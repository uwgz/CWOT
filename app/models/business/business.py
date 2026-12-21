import re

from app.extensions import db
from app.utils.blobstore import StoredFile
from app.models.mixins import TimestampMixin

USERNAME_RE = re.compile(r"^[a-z0-9]{2,30}$")
# A business works at /<its username>/…, so a username can't be one of the site's own addresses.
RESERVED_USERNAMES = frozenset({
    "about", "signin", "signup", "login", "logout", "register", "static", "public", "assets", "api", "admin", "cron",
    "app", "www", "mail", "help", "support", "status", "health", "robots", "sitemap", "favicon", "countwell",
    "platform", "personal", "business", "dashboard", "settings", "account", "accounts", "privacy", "terms", "pricing",
    "offline", "media", "manifest", "sw", "firm", "private", "altar",          # firm/private/altar: config.py prefixes
    "download", "downloads", "desktop",                                       # the desktop app (app/routes/downloads.py)
    "blog", "product", "products", "features", "stories", "contact", "chat",  # the public pages (app/routes/site.py)
})


class Business(TimestampMixin, db.Model):
    """One independent business (tenant). Nothing is shared between businesses."""

    __tablename__ = "businesses"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    # What people type to sign in: one word, lowercase letters and numbers (e.g. "onetransport")
    username = db.Column(db.String(30), nullable=False, unique=True, index=True)
    currency = db.Column(db.String(3), nullable=False, default="RWF")
    # set at creation; confirmed once in Settings. Locked after that, or after the first money record (currency_locked)
    currency_confirmed_at = db.Column(db.DateTime(timezone=True))
    # the last pricing used (Stock → Price); empty = new products get cost + DEFAULT_MARKUP_PERCENT
    price_transport_pct = db.Column(db.Float)    # transport and handling, % of the supplier price
    price_keep_pct = db.Column(db.Float)         # what the owner wants to keep, % of the cost
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # Highest sale number ever given out, so a deleted sale's number (INV-…) is never used again
    last_sale_number = db.Column(db.Integer)
    # Subscription: what this business pays a month (empty = the default in config), and why it is off
    monthly_fee = db.Column(db.BigInteger)
    # Contact details printed on reports (Settings, managers and administrators)
    contact_phone = db.Column(db.String(40))
    contact_email = db.Column(db.String(255))
    contact_address = db.Column(db.String(255))
    tax_id = db.Column(db.String(40))                 # TIN / tax number
    # Receipts and tax (Settings → Receipts and tax, app/utils/taxes.py). Empty country = Rwanda.
    country = db.Column(db.String(2))
    vat_registered = db.Column(db.Boolean)             # prints the tax on receipts; empty = not registered
    tax_added = db.Column(db.Boolean)                  # the tax is added on top of prices (sales tax); empty = inside
    receipt_footer = db.Column(db.String(200))          # e.g. "Thank you! Goods sold are not returned."
    timezone = db.Column(db.String(64))               # everyone's default time zone (empty = Africa/Kigali)
    # Messages colours, chosen by an administrator for everyone (app/models/business/message.py CHAT_*; empty = default)
    chat_mine = db.Column(db.String(7))               # my own bubbles
    chat_theirs = db.Column(db.String(16))            # the other people's bubbles
    chat_bg = db.Column(db.String(16))                # behind the messages
    chat_photo = db.deferred(db.Column(StoredFile("chat", "image/jpeg")))   # or a photo behind them (Vercel Blob)
    chat_photo_version = db.Column(db.Integer)        # empty = no photo; goes up at each upload (cache-busting)
    clock_in_required = db.Column(db.Boolean)         # Settings → Clock in: everyone must clock in before using the app
    manufacturing = db.Column(db.Boolean)             # Settings → Manufacturing (the company's): recipes, Make, Production
    # Settings → Known customers (the company's; empty = 25 % and 5,000): what a known customer may leave to pay later
    credit_share = db.Column(db.Integer)              #   at most this % of an order
    credit_most = db.Column(db.BigInteger)            #   and at most this much owed in all (smallest units)
    on_site = db.Column(db.Boolean)                   # its name and logo on CountWellOne's public site (platform, with its OK)
    bar_color = db.Column(db.String(7))               # the top bar's colour, chosen by an administrator (empty = blue)
    color_primary = db.Column(db.String(7))           # the three colours of the business's logo (empty = CountWellOne's):
    color_second = db.Column(db.String(7))            #   buttons and links; counts and markers; chips, icons and the
    color_third = db.Column(db.String(7))
    share_text = db.Column(db.String(200))             # the text under the name when its address is shared (Settings)             #   brand line (see app/utils/colors.py)
    # The business's own logo (PNG, at most 600 px), shown instead of CountWellOne's. Deferred: loaded only when served.
    logo = db.deferred(db.Column(StoredFile("logos", "image/png")))          # in Vercel Blob (app/utils/blobstore.py)
    logo_version = db.Column(db.Integer)            # empty = no logo; goes up at each upload (cache-busting)
    off_reason = db.Column(db.String(20))     # 'unpaid' (switched off automatically) | 'manual' | empty when on
    # How many computers may use the desktop app (codes made: app/utils/desktop_seats.py); set by the platform
    desktop_seats = db.Column(db.Integer)
    # …and the business's administrator turns it on (Settings → Working offline); empty = fully online
    offline_enabled = db.Column(db.Boolean)

    # a branch is its own business pointing at its company (parent_id); everyone signs in at the company's username
    parent_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    branch_name = db.Column(db.String(40))      # "Nyamata" (the company's own: its main branch, empty = "Main")
    branch_slug = db.Column(db.String(20))      # "nyamata": unique inside the company only
    branch_limit = db.Column(db.Integer)        # the company: how many branches it may have, main included (empty = free)
    changed_ms = db.Column(db.BigInteger)       # when anything on its pages last changed (app/utils/live.py)
    # AI suggests terms: when and by whom they were agreed (kept on the company)
    ai_terms_at = db.Column(db.DateTime)
    ai_terms_by = db.Column(db.String(120))

    users = db.relationship("User", back_populates="business", lazy="dynamic", cascade="all, delete-orphan")

    @property
    def is_branch(self):
        return self.parent_id is not None

    @property
    def company(self):
        """The business people sign in to: itself, or the company this branch belongs to."""
        return db.session.get(Business, self.parent_id) if self.parent_id else self

    def info(self, field):
        """A contact detail (contact_phone, contact_email, contact_address, tax_id): the branch's own, else the main
        branch's — a branch has the same details as the main one until it is given its own."""
        own = getattr(self, field, None)
        return own or (getattr(self.company, field, None) if self.is_branch else None)

    @property
    def branch_label(self):
        return self.branch_name or "Main"

    @property
    def branch_key(self):
        return self.branch_slug or "main"

    @property
    def country_code(self):
        from app.utils.taxes import DEFAULT_COUNTRY
        return self.country or DEFAULT_COUNTRY

    @property
    def country_info(self):
        from app.utils.taxes import country
        return country(self.country)

    @property
    def offline_mode(self):
        """Offline work is paid for now (and so is the Desktop app it needs): app/utils/features.py."""
        from app.utils import features
        return features.has(self, "offline")

    @property
    def ai_suggests(self):
        """AI suggests is paid for now (the menu shows it): app/utils/features.py."""
        from app.utils import features
        return features.has(self, "ai")

    @property
    def desktop_on(self):
        """The Desktop app is paid for now."""
        from app.utils import features
        return features.has(self, "desktop")

    @property
    def ref(self):
        """What identifies the business in page addresses: its username (/altar/subscriptions?business=onetransport)."""
        return self.username

    @staticmethod
    def make_username(text):
        """'One Transport' -> 'onetransport' (used to suggest a username from the business name)."""
        return re.sub(r"[^a-z0-9]", "", (text or "").lower())[:30]

    @staticmethod
    def username_problem(text):
        """None if this is a valid business username, else a message."""
        text = (text or "").strip()
        if any(c.isspace() for c in text):
            return "Business username is one word, with no spaces — e.g. onetransport."
        if not USERNAME_RE.match(text.lower()):
            return "Use 2–30 letters or numbers only, e.g. onetransport."
        if text.lower() in RESERVED_USERNAMES or re.fullmatch(r"p\d+", text.lower()):   # p12 = a personal account
            return f"'{text.lower()}' is used by CountWellOne itself. Pick another business username."
        return None

    @staticmethod
    def currency_problem(code):
        """None if CountWellOne businesses can use this currency code, else a message."""
        from config import BUSINESS_CURRENCIES

        if (code or "").upper() not in BUSINESS_CURRENCIES:
            return "Pick a currency from the list."
        return None

    @property
    def currency_name(self):
        from config import BUSINESS_CURRENCIES

        return BUSINESS_CURRENCIES.get(self.currency, self.currency)

    @property
    def has_records(self):
        """True once anything with an amount exists: a sale, a stock purchase, a money entry, a salary, a product
        price or an employee salary. From then on the currency can't change."""
        from app.models import Employee, Product, SalaryPayment, Sale, StockMovement, Transaction
        from app.utils.tenant import for_business

        checks = [for_business(m, self.id) for m in (Sale, Transaction, StockMovement, SalaryPayment, Product)]
        checks.append(for_business(Employee, self.id).filter(Employee.salary > 0))
        return any(q.first() is not None for q in checks)

    @property
    def currency_locked(self):
        return self.currency_confirmed_at is not None or self.has_records

    @classmethod
    def find(cls, username):
        """Active business with this username (not case-sensitive), or None."""
        username = (username or "").strip().lower()
        if cls.username_problem(username):
            return None
        return cls.query.filter_by(username=username, is_active=True).first()

    @classmethod
    def create(cls, name, username=None, currency="RWF"):
        """username defaults to the name without spaces: 'One Transport' -> 'onetransport'.
        Refused while the price of CountWell Business isn't set (Platform → Settings): every business pays it."""
        from app.routes.platform.subscriptions import missing_price   # (here: the routes import the models)

        problem = missing_price("business")
        if problem:
            raise ValueError(problem)
        name = " ".join((name or "").split())
        if len(name) < 2:
            raise ValueError("Business name must have at least 2 characters.")
        username = (username or cls.make_username(name)).strip()
        problem = cls.username_problem(username)
        if problem:
            raise ValueError(problem)
        username = username.lower()
        if cls.query.filter_by(username=username).first():
            raise ValueError(f"The business username '{username}' is already taken.")
        currency = (currency or "RWF").upper()
        if cls.currency_problem(currency):
            raise ValueError(f"CountWellOne doesn't support the currency '{currency}'.")
        business = cls(name=name, username=username, currency=currency)
        db.session.add(business)
        db.session.flush()  # gives it an id
        return business

    def __repr__(self):
        return f"<Business {self.username}>"
