"""Platform → Settings: contact details, prices and social pages (no defaults: empty stays empty). Saved values go
into app.config; each server re-reads them at most every REFRESH_SECONDS."""
import re
import time
from dataclasses import dataclass

from flask import current_app

REFRESH_SECONDS = 60


@dataclass(frozen=True)
class Setting:
    key: str                  # the .env name
    label: str
    group: str                # contact, prices, social
    kind: str                 # email, phone, text, currency, fee, optional_fee, url, switch ("" off · "on")
    hint: str = ""
    placeholder: str = ""


SETTINGS = (
    Setting("CONTACT_EMAIL", "Where messages arrive", "contact", "email",
            "The Contact page, Flora's questions and account requests are emailed here. Never shown on the site. "
            "Empty: the platform administrator's email.", "countwell@gmail.com"),
    Setting("CONTACT_PHONE", "Phone", "contact", "phone", "Shown on the Contact page, with WhatsApp and Call.", "+250 788 888 888"),
    Setting("CONTACT_ADDRESS", "Address", "contact", "text", "Shown on the Contact page with a Google map. Empty: no address, no map.",
            "KG 11 Ave, Kigali, Rwanda"),
    Setting("CONTACT_HOURS", "Working hours", "contact", "text", "Under the address, and beside Call. Empty: not shown.",
            "Monday to Saturday, 8:00 to 18:00"),
    Setting("SUBSCRIPTION_CURRENCY", "Currency of the prices", "prices", "currency",
            "Change it whenever you need, with the prices. Every payment keeps the currency it was received in."),
    Setting("SUBSCRIPTION_MONTHLY_FEE", "CountWell Business, a month", "prices", "fee",
            "For every business without its own price, for the months not yet paid. Empty: “ask us”, nothing charged.", "9.99"),
    Setting("PERSONAL_SUBSCRIPTION_MONTHLY_FEE", "CountWell Personal, a month", "prices", "fee", "", "4.99"),
    Setting("DESKTOP_MONTHLY_FEE", "Windows app, a month", "prices", "fee", "", "4.99"),
    Setting("OFFLINE_MONTHLY_FEE", "Offline work, a month", "prices", "fee", "", "2.99"),
    Setting("AI_MONTHLY_FEE", "AI suggests, a month (each business or personal account)", "prices", "optional_fee",
            "Empty: the page says “ask us”, and a payment can still be recorded.", "2"),
    Setting("BRANCH_MONTHLY_FEE", "Each extra branch, a month", "prices", "optional_fee",
            "Empty: the pricing page says “ask us”.", "2"),
    Setting("ABOUT_COMPANY", "About CountWell One", "flora", "long",
            "Who made CountWell One, when and where: what Flora says when visitors ask. Only what you want said "
            "publicly. Empty: she passes those questions to you.",
            "Made by Jean Habimana in Kigali, throughout 2026, for the shops and businesses he knew."),
    Setting("SOCIAL_FACEBOOK", "Facebook", "social", "url", "", "https://facebook.com/…"),
    Setting("SOCIAL_INSTAGRAM", "Instagram", "social", "url", "", "https://instagram.com/…"),
    Setting("SOCIAL_X", "X (Twitter)", "social", "url", "", "https://x.com/…"),
    Setting("SOCIAL_LINKEDIN", "LinkedIn", "social", "url", "", "https://linkedin.com/company/…"),
    Setting("SOCIAL_YOUTUBE", "YouTube", "social", "url", "", "https://youtube.com/@…"),
    Setting("SOCIAL_TIKTOK", "TikTok", "social", "url", "", "https://tiktok.com/@…"),
    Setting("AI_SUGGESTS_GEMINI", "Gemini writes the wording", "ai", "switch",
            "Off: the AI suggests pages use CountWell One's own sentences and nothing is sent to Gemini. On: Gemini words "
            "them too, when AI_SUGGESTS_SEND and GEMINI_API_KEY are set on the server."),
)
BY_KEY = {s.key: s for s in SETTINGS}
GROUPS = (("contact", "Contact", "How people reach CountWell One (the Contact page, Flora, the footer)."),
          ("prices", "Prices", "What the pricing page shows and what is charged."),
          ("social", "Social media", "Links in the footer and on the Contact page. Empty: not shown."),
          ("flora", "Flora", "What Flora, the assistant on the website, may say about CountWell One the company."),
          ("ai", "AI suggests", "Every number on the AI suggests pages is worked out by CountWell One. Gemini can only "
                                "word the suggestions."))

def _state(app):
    """This app's memory: when to read again, the values before anything was saved, and what was applied."""
    return app.extensions.setdefault("platform_settings", {"next_read": 0.0, "applied": set(),
                                                           "env": {s.key: app.config.get(s.key) for s in SETTINGS}})


def apply_saved(app, force=False):
    """Saved values into app.config (at most once a minute per server, or now when force). Never stops a page:
    if the table can't be read, the current values stay."""
    state = _state(app)
    now = time.monotonic()
    if not force and now < state["next_read"]:
        return
    state["next_read"] = now + (0 if app.config.get("TESTING") else REFRESH_SECONDS)
    from app.extensions import db
    from app.models import PlatformSetting

    env = state["env"]
    try:
        saved = {row.key: row.value for row in PlatformSetting.query.all() if row.key in BY_KEY}
    except Exception:  # noqa: BLE001 — keep the settings already applied
        db.session.rollback()
        return
    for key in state["applied"] - set(saved):                  # (a row removed, e.g. by hand in the database)
        app.config[key] = env.get(key)
    for key, value in saved.items():
        app.config[key] = value
    state["applied"] = set(saved)


def _payment_models():
    from app.models import FeaturePayment, PersonalSubscriptionPayment, SubscriptionPayment

    return SubscriptionPayment, PersonalSubscriptionPayment, FeaturePayment


def payments_recorded():
    """True once any subscription or feature payment exists."""
    return any(model.query.first() is not None for model in _payment_models())


def currency_changes(before, after):
    """The prices' currency goes from `before` to `after`: prices agreed with each business and person were in
    `before`, so they are cleared and everyone pays the new prices. The caller commits."""
    from app.extensions import db
    from app.models import Business, PersonalUser

    if before and after != before:
        for model in (Business, PersonalUser):
            model.query.filter(model.monthly_fee.isnot(None)).update({"monthly_fee": None}, synchronize_session=False)
    db.session.flush()


def problem(setting, value, currency):
    """None when `value` is right for `setting`, else what is wrong."""
    import config
    from app.utils.money import AmountError, parse

    if len(value) > (1000 if setting.kind == "long" else 300):
        return "That is too long."
    if setting.kind == "email" and value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        return "Enter a valid email address."
    if setting.kind == "phone" and value:
        digits = re.sub(r"\D", "", value)
        if not 7 <= len(digits) <= 15 or re.search(r"[^\d\s+()\-.]", value):
            return "Enter a phone number with its country code, like +250 788 888 888."
    if setting.kind == "url" and value and not re.fullmatch(r"https://[^\s<>\"']+\.[^\s<>\"']+", value):
        return "Enter the full address of the page, starting with https://."
    if setting.kind == "switch" and value not in ("", "on"):
        return "Pick On or Off."
    if setting.kind == "currency" and value and value not in config.BUSINESS_CURRENCIES:
        return "Pick a currency from the list."
    if setting.kind in ("fee", "optional_fee"):
        if not value:
            return None                                          # empty: not set ("ask us", nothing charged)
        if not currency:
            return "Pick the currency of the prices first."
        try:
            if parse(value, currency) <= 0:
                return "A price can't be zero or below zero: leave it empty until you know it."
        except AmountError as e:
            return str(e)
    return None


def save(form, admin_email):
    """Check every setting in `form` and save those that changed. Returns ({key: problem}, [labels saved])."""
    from app.extensions import db
    from app.models import PlatformSetting

    values = {s.key: " ".join(str(form.get(s.key, current_app.config.get(s.key) or "")).split()) for s in SETTINGS}
    values["SUBSCRIPTION_CURRENCY"] = values["SUBSCRIPTION_CURRENCY"].upper()
    currency = values["SUBSCRIPTION_CURRENCY"]
    problems = {s.key: p for s in SETTINGS if (p := problem(s, values[s.key], currency))}
    if problems:
        return problems, []
    # the currency before, from the database (this server's copy can be a minute old)
    saved = db.session.get(PlatformSetting, "SUBSCRIPTION_CURRENCY")
    before = str(saved.value if saved is not None else current_app.config.get("SUBSCRIPTION_CURRENCY") or "").upper()
    if currency != before:
        currency_changes(before, currency)
    changed = []
    for s in SETTINGS:                                     # every one is kept as written, empty included
        row = db.session.get(PlatformSetting, s.key)
        if row is not None and row.value == values[s.key]:
            continue
        if row is None and not values[s.key] and not current_app.config.get(s.key):
            continue                                       # (empty and never set: nothing to keep)
        row = row or PlatformSetting(key=s.key)
        row.value, row.updated_by = values[s.key], admin_email
        db.session.add(row)
        changed.append(s.label)
    db.session.commit()
    apply_saved(current_app._get_current_object(), force=True)
    return {}, changed


def init_app(app):
    _state(app)

    @app.before_request
    def _platform_settings():
        apply_saved(app)
