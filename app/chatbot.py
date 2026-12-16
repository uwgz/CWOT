"""Flora, the chat assistant on the public pages. She answers from what the public pages say (app/site_content.py)
and the platform's prices; a question is matched by its words (strong words 2, question words 1, at least 2 to
answer). What she can't answer is emailed to the platform's administrator.

    answer = SiteAssistant.for_this_site().answer("how much is it?")     # Answer(text, link, link_label) or None
"""
import re
import unicodedata
from dataclasses import dataclass

from app.site_content import FAQ, PRODUCTS

LEAST_SCORE = 2
STRONG = 2
WEAK = 1
# words too common to tell one question from another
COMMON = set("""a an and are as at be by can could do does for from have how i if in is it its me my of on or our
should so the there this to was we what when where which who why will with would you your yes no please tell know
le la les un une des de du et est que qui quoi comment pour avec dans je tu vous nous mon ma mes votre vos il elle
""".split())

GREETINGS = {"hello", "hi", "hey", "there", "bonjour", "salut", "good", "morning", "afternoon", "evening", "muraho",
             "mwaramutse", "habari", "thank", "thanks", "merci", "ok", "okay"}


# the visitor wants an account → the "Help me create an account" questions
ACCOUNT_WISH = re.compile(
    r"\b(?:cr[ea]{1,2}te?|crate|open|make|new|get|need|want|register|set ?up|sign ?up|cr[ée]er|ouvrir|avoir)\b"
    r".{0,30}\b(?:account|acount|accout|compte)s?\b"
    r"|\b(?:account|compte)s?\b.{0,20}\b(?:create|creation|open|opening|cr[ée]er|ouvrir|cr[ée]ation)\b"
    r"|\bsign ?up\b|\bs'inscrire\b", re.IGNORECASE)


def wants_account(text):
    return bool(ACCOUNT_WISH.search(text or ""))


# the visitor asks to go on in the other language (not a question about the app's languages)
_SPEAK = r"(?:speak|talk|write|answer|reply|respond|chat|continue|go on|switch(?: to)?|change(?: to)?|use)"
LANGUAGE_WISH = {
    "en": re.compile(
        rf"\b(?:only|just)\s+(?:speak|understand|read)\s+english\b|\b(?:i\s+)?(?:speak|understand)\s+english\b(?!.*\?)"
        rf"|\b{_SPEAK}\s+(?:in\s+)?english\b|\benglish,?\s+please\b|\bin\s+english,?\s+please\b"
        r"|\b(?:don'?t|do not|can'?t|cannot)\s+(?:speak|understand|read)\s+french\b"
        r"|\ben\s+anglais\b|\bparle[sz]?\s+(?:en\s+)?anglais\b|\b(?:ne\s+)?(?:parle|comprends)\s+pas\s+(?:le\s+)?fran[cç]ais\b",
        re.IGNORECASE),
    "fr": re.compile(
        r"\ben\s+fran[cç]ais\b(?!.*\?)|\bparle[sz]?\s+(?:en\s+)?fran[cç]ais\b|\bfran[cç]ais,?\s+(?:s'il|svp|please)\b"
        r"|\b(?:ne\s+)?(?:parle|comprends)\s+pas\s+(?:l')?anglais\b"
        rf"|\b(?:only|just)\s+(?:speak|understand|read)\s+french\b|\b{_SPEAK}\s+(?:in\s+)?french\b|\bfrench,?\s+please\b"
        r"|\b(?:don'?t|do not|can'?t|cannot)\s+(?:speak|understand|read)\s+english\b",
        re.IGNORECASE),
}


def asked_language(text, now):
    """The language the visitor asks Flora to go on in ("en" / "fr"), when it is not the one she speaks now."""
    for lang, wish in LANGUAGE_WISH.items():
        if lang != now and wish.search(text or ""):
            return lang
    return None


@dataclass(frozen=True)
class Answer:
    text: str
    link: str | None = None            # a path on this site, e.g. /pricing
    link_label: str | None = None


@dataclass(frozen=True)
class KnownQuestion:
    question: str                      # as shown in the suggestions
    answer: str
    strong_words: frozenset
    link: str | None = None
    link_label: str | None = None
    values: tuple = ()                 # (name, value) filled into the answer, e.g. the prices


def words_of(text):
    """'How much does it cost?' → {'much', 'cost'}: lower case, no accents, no common words, singular-ish."""
    plain = unicodedata.normalize("NFKD", (text or "").lower())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    found = set()
    # "what'sapp" is WhatsApp: words with an apostrophe count both joined and apart
    for word in re.findall(r"[a-z0-9]+", plain) + re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", plain)):
        if word in COMMON or len(word) < 2:
            continue
        found.add(word[:-1] if len(word) > 3 and word.endswith("s") else word)
    return found


class SiteAssistant:
    """The known questions, and the best answer to a visitor's question."""

    def __init__(self, known):
        self.known = known
        # each answer's words, written the same way as a visitor's ("sales" → "sale", no accents)
        self._strong = [words_of(" ".join(item.strong_words)) for item in known]
        self._weak = [words_of(item.question) for item in known]

    def best_match(self, question):
        """(KnownQuestion, score) of the best answer, or (None, 0)."""
        for item in self.known:                             # a suggestion, as it was offered
            if item.question == (question or "").strip():
                return item, LEAST_SCORE * 10
        asked = words_of(question)
        best, best_score = None, 0
        for item, strong, weak in zip(self.known, self._strong, self._weak):
            score = STRONG * len(asked & strong) + WEAK * len(asked & weak)
            if score > best_score:
                best, best_score = item, score
        return (best, best_score) if best_score >= LEAST_SCORE else (None, best_score)

    def answer(self, question, translate=lambda text, **values: text.format(**values) if values else text):
        """The answer to a question, in the page's language (translate), or None when the assistant doesn't know."""
        item, _ = self.best_match(question)
        if item is None:
            return None
        return Answer(translate(item.answer, **dict(item.values)), item.link,
                      translate(item.link_label) if item.link_label else None)

    @staticmethod
    def is_greeting(question):
        """'Hello!', 'bonjour', 'hi there': answered with a hello, never passed on."""
        asked = words_of(question)
        return bool(asked) and asked <= GREETINGS

    def suggestions(self, how_many=6):
        return [item.question for item in self.known[:how_many]]

    @classmethod
    def for_this_site(cls, prices=None, links=None, phone=""):
        """prices: {"fee", "desktop", "offline", "personal", "cur"}; links: paths from routes/site.py; phone: ours."""
        prices = prices or {}
        links = links or {}
        all_set = all(prices.get(k) for k in ("fee", "desktop", "offline", "personal", "cur"))
        known = [
            KnownQuestion("How much does it cost?",
                          "CountWell Business is {fee} {cur} a month, and the first month is free. The Windows app adds "
                          "{desktop} {cur} a month and Offline work {offline} {cur}. CountWell Personal is {personal} {cur} a "
                          "month. Everyone in the business is included: no price per person." if all_set else
                          "The first month is free. For the prices, ask us: we answer quickly. Everyone in the business is "
                          "included: no price per person.",
                          frozenset({"price", "cost", "much", "fee", "pay", "subscription", "prix", "cout", "tarif", "combien",
                                     "expensive", "cheap", "plan"}),
                          links.get("pricing"), "See the prices",
                          tuple((k, prices.get(k, "")) for k in ("fee", "desktop", "offline", "personal", "cur"))),
            KnownQuestion("How do I start?",
                          "Press Start your free month and tell us your business name and what you sell. The first month "
                          "is free, and we set it up with you.",
                          frozenset({"start", "begin", "sign", "account", "register", "trial", "free", "open", "commencer",
                                     "essai", "inscrire", "compte", "join", "create"}),
                          links.get("contact_start"), "Start your free month"),
            KnownQuestion("How do I pay?",
                          "By the month, or for 3, 6 or 12 months — cash, mobile money or bank transfer.",
                          frozenset({"pay", "payment", "momo", "mobile", "money", "cash", "bank", "transfer", "card", "payer",
                                     "paiement", "month", "year"}),
                          links.get("pricing"), "See the prices"),
            KnownQuestion("How can I reach you?",
                          ("Call us or write on WhatsApp: {phone}. You can also write to us on the Contact page." if phone else
                           "Write to us on the Contact page: we answer quickly."),
                          frozenset({"whatsapp", "phone", "call", "contact", "reach", "talk", "number", "speak", "email",
                                     "telephone", "appeler", "contacter", "joindre", "numero", "parler", "address"}),
                          links.get("contact"), "Contact page", (("phone", phone),)),
        ]
        strong_by_faq = {
            "Do I need to install anything?": {"install", "download", "app", "browser", "installer", "telecharger"},
            "Why a code by email?": {"code", "security", "secure", "safe", "password", "hack", "securite", "otp"},
            "Can my staff see my profit?": {"staff", "employee", "worker", "manager", "role", "permission", "employe",
                                            "personnel", "profit", "see"},
            "Does it work without internet?": {"internet", "offline", "network", "connection", "ligne", "hors", "data"},
            "What happens if I stop paying?": {"stop", "cancel", "unpaid", "late", "pause", "arreter", "annuler"},
            "Can it look like my business?": {"logo", "colour", "color", "brand", "branding", "couleur", "marque", "look"},
            "Which languages?": {"language", "english", "french", "francais", "anglais", "langue", "kinyarwanda", "swahili"},
            "Can my business see my personal money?": {"private", "privacy", "personal", "prive", "personnel"},
            "I own a business and use CountWell Personal. Can the two be linked?": {"link", "linked", "connect", "both",
                                                                                   "lier", "relier"},
        }
        known += [KnownQuestion(q, a, frozenset(strong_by_faq.get(q, ())), links.get("pricing_faq"), "Good to know")
                  for q, a in FAQ]
        product_words = {
            "sales": {"sale", "sell", "receipt", "invoice", "customer", "owe", "debt", "vente", "recu", "facture", "client"},
            "stock": {"stock", "inventory", "product", "shelf", "warehouse", "store", "goods", "inventaire", "produit"},
            "manufacture": {"manufacture", "manufacturing", "make", "production", "recipe", "factory", "fabrication",
                            "recette", "produce"},
            "finance": {"profit", "expense", "salary", "finance", "money", "report", "loss", "depense", "salaire", "rapport",
                        "accounting", "comptabilite", "book", "excel", "pdf", "export"},
            "team": {"team", "staff", "clock", "punch", "attendance", "message", "equipe", "presence", "employee"},
            "checks": {"audit", "survey", "check", "tracker", "document", "sondage", "controle"},
            "branches": {"branch", "branches", "shop", "location", "succursale", "boutique", "agence", "several"},
            "desktop": {"windows", "desktop", "computer", "pc", "offline", "ordinateur"},
            "phone": {"phone", "mobile", "android", "iphone", "tablet", "telephone", "web", "browser"},
            "personal": {"personal", "loan", "property", "goal", "saving", "savings", "pret", "epargne", "objectif", "home"},
        }
        for p in PRODUCTS:
            known.append(KnownQuestion(f"What is {p['label']}?", p["intro"], frozenset(product_words.get(p["key"], ())),
                                       links.get(f"product:{p['key']}"), p["label"]))
        return cls(known)


# ---------------------------------------------------------------- "Help me create an account"
# asked one by one (js/site-chat.js); on "Yes" the answers are emailed to the platform's administrator, who creates
# the account. check_account_request checks them on the server.
@dataclass(frozen=True)
class AccountQuestion:
    key: str
    label: str                         # in the summary and the email
    ask: str                           # what Flora asks
    answer_type: str                   # text, email, phone, currency, choice, business_username, personal_username
    optional: bool = False
    choices: tuple = ()                # (value, words on the button)
    hint: str = ""                     # under the question, in small


EXTRAS = (("business", "CountWell Business only"), ("desktop", "With the Windows app"),
          ("offline", "With the Windows app and Offline work"))

ACCOUNT_QUESTIONS = {
    "business": (
        AccountQuestion("business_name", "Business name", "What is the business called?", "text"),
        AccountQuestion("business_username", "Business username", "Pick a username for the business. It goes in your "
                        "sign-in address, like countwell.one/onetransport.", "business_username", optional=True,
                        hint="2 to 30 small letters or numbers, no spaces."),
        AccountQuestion("admin_name", "Administrator", "What is your full name? You will be the business's first "
                        "administrator, and you add your team yourself.", "text"),
        AccountQuestion("admin_email", "Administrator's email", "Your email? Your sign-in details and codes go there.", "email"),
        AccountQuestion("phone", "Phone", "A phone number we can call or WhatsApp?", "phone"),
        AccountQuestion("currency", "Currency", "Which currency does the business work in?", "currency"),
        AccountQuestion("extras", "Plan", "Which plan would you like? (The first month is free.)", "choice", choices=EXTRAS),
    ),
    "personal": (
        AccountQuestion("name", "Name", "What is your full name?", "text"),
        AccountQuestion("email", "Email", "Your email? Your sign-in details go there.", "email"),
        AccountQuestion("phone", "Phone", "A phone number we can call or WhatsApp?", "phone"),
        AccountQuestion("currency", "Currency", "Which currency should your totals be in?", "currency"),
        AccountQuestion("username", "Username", "Would you like a username? Like jean.habimana.", "personal_username",
                        optional=True, hint="Letters with at least one dot, no numbers."),
    ),
}
ACCOUNT_KINDS = (("business", "A business"), ("personal", "Me, personally (CountWell Personal)"))


def account_currencies(kind):
    """The currencies each kind of account can use (the same lists the platform offers when it creates them)."""
    import config

    return list(config.BUSINESS_CURRENCIES) if kind == "business" else list(config.CAD_TO_OTHERS)


def account_answer_problem(question, answer, kind):
    """None when `answer` is right for `question`, else what is wrong (in plain words, for Flora to say)."""
    answer = (answer or "").strip()
    if not answer:
        return None if question.optional else "Please answer this one."
    if len(answer) > 200:
        return "That is a little long. Please shorten it."
    if question.answer_type == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", answer):
        return "That doesn't look like an email address. Please check it."
    if question.answer_type == "phone":
        digits = re.sub(r"\D", "", answer)
        if not (7 <= len(digits) <= 15) or re.search(r"[^\d\s+()\-.]", answer):
            return "Please give a phone number with its digits, like +250 788 123 456."
    if question.answer_type == "currency" and answer.upper() not in account_currencies(kind):
        return "Please pick one of the currencies offered."
    if question.answer_type == "choice" and answer not in dict(question.choices):
        return "Please pick one of the answers offered."
    if question.answer_type == "business_username":
        from app.models.business.business import RESERVED_USERNAMES

        if not re.fullmatch(r"[a-z0-9]{2,30}", answer) or answer in RESERVED_USERNAMES or answer in {"firm", "private", "altar"}:
            return "Use 2 to 30 small letters or numbers, no spaces (and not a word the site uses, like sales)."
    if question.answer_type == "personal_username":
        from app.models.personal import username as usernames

        return usernames.problem(answer)
    return None


def check_account_request(kind, details):
    """(clean details in the order asked, {key: problem}) for an account request from Flora."""
    if kind not in ACCOUNT_QUESTIONS:
        return {}, {"kind": "Please pick a business or a personal account."}
    clean, problems = {}, {}
    for question in ACCOUNT_QUESTIONS[kind]:
        answer = " ".join(str((details or {}).get(question.key) or "").split())
        if question.answer_type in ("business_username", "personal_username", "email"):
            answer = answer.lower()
        if question.answer_type == "currency":
            answer = answer.upper()
        problem = account_answer_problem(question, answer, kind)
        if problem:
            problems[question.key] = problem
        clean[question.key] = answer
    return clean, problems


def account_questions_for_the_page(kind, translate=lambda text: text):
    """What js/site-chat.js needs to ask one kind of account's questions, in the page's language."""
    return [{"key": q.key, "label": translate(q.label), "ask": translate(q.ask), "type": q.answer_type,
             "optional": q.optional, "hint": translate(q.hint) if q.hint else "",
             "choices": [[value, translate(words)] for value, words in q.choices]
                        or ([[c, c] for c in account_currencies(kind)] if q.answer_type == "currency" else [])}
            for q in ACCOUNT_QUESTIONS[kind]]
