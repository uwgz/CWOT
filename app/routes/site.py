"""Public pages: products (/product/<key>), prices (/pricing) and the blog (/blog). Words: app/site_content.py."""
import re

from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, session, url_for
from markupsafe import Markup, escape

from app.models import BlogPost
from app.site_content import BY_KEY, GROUPS, PRODUCTS

bp = Blueprint("site", __name__)

# landing pictures with a dark version (<name>-dark.webp); listed here as the pictures aren't on the server
# (tests/test_landing.py checks the list)
DARK_PICTURES = frozenset({
    "d-dashboard", "d-punch", "d-stock", "d-finance", "d-reports", "d-employees", "d-work", "d-audit", "d-trackers",
    "p-dashboard", "p-punch", "p-sales", "p-stock", "p-manufacture", "p-messages",
    "d-sales", "d-orders-menu", "d-orders-history", "d-orders-chat", "d-messages",
    "d-manufacture", "d-manufacture-threads", "d-make",
    "d-insights", "d-analysis", "d-analysis-products", "personal-ai", "personal-dashboard", "d-offline",
})


@bp.record_once
def _pictures_with_a_dark_version(state):
    state.app.jinja_env.globals["dark_pictures"] = DARK_PICTURES


def site_context():
    """What every public page needs: the Products menu, the contact links and the prices."""
    from datetime import date

    from app.routes.platform.subscriptions import fee_currency

    phone = current_app.config.get("CONTACT_PHONE", "")
    # buttons asking for an account open the Contact page with the subject chosen
    mail_start = url_for("site.contact", about="start")
    mail_personal = url_for("site.contact", about="personal")
    return {"mail_start": mail_start, "mail_personal": mail_personal, "products": PRODUCTS, "product_groups": GROUPS,
            "contact_phone": phone, "whatsapp": re.sub(r"\D", "", phone), "now_year": date.today().year,
            "fee_cur": fee_currency(),
            "socials": socials(phone), "trusted": trusted(),
            "flora": flora_for_the_page()}


_TRUSTED = {}               # {"at": monotonic seconds, "data": …}: counted at most every 10 minutes
TRUSTED_SECONDS = 600


def trusted():
    """"Trusted by …": real counts (businesses, this month's records, Personal accounts), countries, and the
    businesses that agreed to be shown. None while there is no business."""
    from datetime import date as _date
    from time import monotonic

    from app.models import Business, PersonalUser, Sale, StockMovement, Transaction
    from app.utils.taxes import COUNTRIES

    keep = 0 if current_app.config.get("TESTING") else TRUSTED_SECONDS
    if keep and _TRUSTED and _TRUSTED["at"] > monotonic():
        return _TRUSTED["data"]
    companies = Business.query.filter(Business.parent_id.is_(None), Business.is_active.is_(True))
    count = companies.count()
    data = None
    if count:
        first = _date.today().replace(day=1)
        records = (Sale.query.filter(Sale.sold_on >= first).count()
                   + Transaction.query.filter(Transaction.occurred_on >= first, Transaction.source.is_(None)
                                              | Transaction.source.in_(("manual", "rental", "salary_payment"))).count()
                   + StockMovement.query.filter(StockMovement.occurred_on >= first,
                                                StockMovement.kind.in_(("purchase", "made"))).count())
        countries = sorted({COUNTRIES[c]["name"] for (c,) in companies.with_entities(Business.country) if c in COUNTRIES})
        shown = (companies.filter(Business.on_site.is_(True)).order_by(Business.name).limit(24).all())
        data = {"businesses": count, "records": records, "personal": PersonalUser.query.count(), "countries": countries,
                "logos": [{"name": b.name, "logo": url_for("media.logo", username=b.username, v=b.logo_version)
                           if b.logo_version else None} for b in shown]}
    if keep:
        _TRUSTED.update(at=monotonic() + keep, data=data)
    return data


SOCIALS = [("facebook", "Facebook"), ("instagram", "Instagram"), ("x", "X"), ("linkedin", "LinkedIn"),
           ("youtube", "YouTube"), ("tiktok", "TikTok")]


def socials(phone=""):
    """The footer's social media: [(key, name, address)] for each page set in the config (SOCIAL_FACEBOOK …), and
    WhatsApp when there is a contact phone. Only real https addresses are shown."""
    out = []
    for key, name in SOCIALS:
        url = (current_app.config.get(f"SOCIAL_{key.upper()}") or "").strip()
        if url.startswith("https://"):
            out.append((key, name, url))
    digits = re.sub(r"\D", "", phone or "")
    if digits:
        out.append(("whatsapp", "WhatsApp", f"https://wa.me/{digits}"))
    return out


@bp.route("/product/<key>")
def product(key):
    item = BY_KEY.get(key) or abort(404)
    others = [p for p in PRODUCTS if p["key"] != key]
    return render_template("site/product.html", p=item, others=others, page_title=item["label"], **site_context())


@bp.route("/pricing")
def pricing():
    """The bill builder: tick what you need, see what you pay a month and for 1, 3, 6 or 12 months."""
    from app.routes.platform.subscriptions import fee_currency, set_price
    from app.utils.branches import FREE_BRANCHES
    from app.utils.money import decimals, price

    cur = fee_currency()
    # prices in the smallest unit (None = "ask us"), so the bill adds up exactly
    plans = {"business": set_price("SUBSCRIPTION_MONTHLY_FEE"), "desktop": set_price("DESKTOP_MONTHLY_FEE"),
             "offline": set_price("OFFLINE_MONTHLY_FEE"), "personal": set_price("PERSONAL_SUBSCRIPTION_MONTHLY_FEE"),
             "branch": set_price("BRANCH_MONTHLY_FEE")}
    shown = {key: price(minor, cur) if minor is not None else None for key, minor in plans.items()}   # 10, 7.50
    from app.site_content import FAQ

    return render_template("site/pricing.html", plans=plans, shown=shown, free_branches=FREE_BRANCHES, faq=FAQ,
                           decimals=decimals(cur), page_title="Pricing", **site_context())


# ---------------------------------------------------------------- the blog
def story_html(text):
    """A story as written on the platform: blank lines between paragraphs; "## " a heading, "> " a quote,
    "- " list items, **bold**. Everything else is plain text (escaped)."""
    out = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        lines = [ln.rstrip() for ln in block.strip().splitlines() if ln.strip()]
        if not lines:
            continue

        def inline(s):
            return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", str(escape(s)))

        if lines[0].startswith("## "):
            out.append(f"<h2>{inline(lines[0][3:])}</h2>")
            lines = lines[1:]
            if not lines:
                continue
        if all(ln.startswith("- ") for ln in lines):
            out.append("<ul>" + "".join(f"<li>{inline(ln[2:])}</li>" for ln in lines) + "</ul>")
        elif all(ln.startswith(">") for ln in lines):
            out.append("<blockquote>" + "<br>".join(inline(ln.lstrip('> ')) for ln in lines) + "</blockquote>")
        else:
            out.append("<p>" + "<br>".join(inline(ln) for ln in lines) + "</p>")
    return Markup("\n".join(out))


def cover_url(post, external=False):
    return url_for("site.blog_cover", slug=post.slug, v=post.cover_version, _external=external) if post.cover_version else None


@bp.route("/blog")
def blog():
    """Like a newspaper: the newest story big at the top, then the others (a category chosen: only those)."""
    posts = BlogPost.published().all()
    category = request.args.get("category")
    lead = posts[0] if posts else None
    shown = [p for p in posts[1:] if not category or p.category == category]
    categories = sorted({p.category for p in posts[1:]})
    return render_template("site/blog.html", lead=lead, posts=shown, categories=categories, category=category,
                           cover_url=cover_url, subscribed=request.args.get("subscribed"), page_title="Blog",
                           **site_context())


@bp.route("/blog/subscribe", methods=["POST"])
def blog_subscribe():
    """Subscribe: subscribed at once, with a welcome email (and a one-click unsubscribe link in every email)."""
    from app.utils import ratelimit
    from app.utils.i18n import current
    from app.utils.newsletter import subscribe

    if request.form.get("website"):                         # hidden from people; robots fill in every field
        return redirect(url_for("site.blog", subscribed="yes") + "#subscribe")
    email = "".join((request.form.get("email") or "").split()).lower()[:255]
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return redirect(url_for("site.blog", subscribed="bad") + "#subscribe")
    ratelimit.check("contact")
    _, new = subscribe(email, current())
    return redirect(url_for("site.blog", subscribed="yes" if new else "already") + "#subscribe")


@bp.route("/unsubscribe/<token>")
def news_unsubscribe(token):
    """The link at the bottom of every email: one click, no sign-in."""
    from app.utils.newsletter import unsubscribe

    return redirect(url_for("site.blog", subscribed="no" if unsubscribe(token) else "gone") + "#subscribe")


@bp.route("/blog/<slug>")
def blog_post(slug):
    post = BlogPost.query.filter_by(slug=slug).first()
    if post is None or not post.is_published:
        abort(404)
    more = [p for p in BlogPost.published().limit(4) if p.id != post.id][:3]
    return render_template("site/post.html", post=post, body=story_html(post.words()[2]), more=more, cover_url=cover_url,
                           share_url=url_for("site.blog_post", slug=post.slug, _external=True),
                           page_title=post.title_here, **site_context())


@bp.route("/blog/<slug>/cover.jpg")
def blog_cover(slug):
    from app.routes.business.media import _send

    post = BlogPost.query.filter_by(slug=slug).first()
    if post is None or not post.cover_version or not post.is_published:
        abort(404)
    data = post.cover
    if not data:
        abort(404)
    response = _send(data, "image/jpeg")
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if request.args.get("v") else "no-cache"
    return response


# ---------------------------------------------------------------- contact
def inbox():
    """Where messages from the site arrive (the Contact page, Flora, account requests): CONTACT_EMAIL (Platform →
    Settings), else the platform administrator's email. Never shown on the site."""
    return current_app.config.get("CONTACT_EMAIL") or current_app.config.get("PLATFORM_ADMIN_EMAIL")


# What a message or an email to us is about: (subject, first lines of the email, label on the Contact page)
TOPICS = {
    "start": ("I want CountWell One for my business",
              ["Business name:", "Your name:", "Phone:", "What you sell:", ""], "An account for my business"),
    "personal": ("I want a CountWell Personal account", ["Your name:", "Phone:", ""], "A CountWell Personal account"),
    "help": ("I need help with CountWell One", ["Business or username:", "What happened:", ""], "Help with CountWell One"),
    "other": ("A question about CountWell One", [""], "Something else"),
}
MESSAGE_LIMIT = 4000
PLAN_LIMIT = 800


def chosen_plan():
    """The plan ticked on the pricing page (?bill=…, written by its "Start your free month"): plain lines, kept short."""
    text = (request.args.get("bill") or "").replace("\r", "")
    lines = [re.sub(r"[^\w .,:;/×+()\-–—%@]", "", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)[:PLAN_LIMIT]


def first_lines(about, plan=""):
    """The first lines of a message about `about`, with the chosen plan under them."""
    _, lines, _ = TOPICS.get(about, TOPICS["other"])
    return "\n".join(lines) + (f"\n{plan}\n" if plan else "")


@bp.route("/signup")
def signup():
    """"Sign up": CountWell One creates every account, so this says how to ask for one and what happens next.
    ?for=business|personal marks the one the visitor came for (from that sign-in page)."""
    chosen = request.args.get("for") if request.args.get("for") in ("business", "personal") else None
    return render_template("site/signup.html", chosen=chosen, page_title="Sign up",
                           mail_subjects={k: TOPICS[k][0] for k in ("start", "personal")}, **site_context())


@bp.route("/ai-terms")
def ai_terms():
    """The terms of AI suggests (Business and Personal): what is worked out, what goes to Google Gemini, what never does."""
    return render_template("site/ai_terms.html", page_title="AI suggests terms", **site_context())


@bp.route("/contact", methods=["GET", "POST"])
def contact():
    """The Contact page: address, map, hours, phone, WhatsApp, and a message sent after "I am not a robot". Our email
    address is never shown."""
    from app.utils import human_check, ratelimit

    sent, errors = False, {}
    about = request.args.get("about") if request.args.get("about") in TOPICS else "start"
    plan = chosen_plan()
    ready = (request.args.get("text") or "").replace("\r", "")[:MESSAGE_LIMIT]      # a message written for them (rates)
    form = {"name": "", "email": "", "about": about, "message": ready or (first_lines(about, plan) if plan else "")}
    if request.method == "POST":
        form = {key: (request.form.get(key) or "").strip() for key in ("name", "email", "about", "message")}
        if request.form.get("website"):                     # hidden from people; robots fill in every field
            return redirect(url_for("site.contact", sent=1))
        if not human_check.is_human():
            errors["human"] = "Please show you are not a robot first (the shapes)."
        if not form["name"]:
            errors["name"] = "Your name, please."
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", form["email"]):
            errors["email"] = "An email address we can answer, please."
        if form["about"] not in TOPICS:
            form["about"] = "other"
        if len(form["message"]) < 10:
            errors["message"] = "A few words about what you need, please."
        if not errors:
            ratelimit.check("contact")
            from app.utils.mail import send_email

            subject, _, label = TOPICS[form["about"]]
            result = send_email(inbox(), f"Contact page: {subject}", wait=True,
                       reply_to=form["email"], title="A message from the Contact page",
                       intro=f"{form['name'][:120]} wrote to CountWell One. Reply to this email to answer them.",
                       rows=[("Name", form["name"][:120]), ("Email", form["email"][:200]), ("About", label)],
                       paragraphs=[form["message"][:MESSAGE_LIMIT]], footer_quote=False)
            if result.get("sent"):
                return redirect(url_for("site.contact", sent=1))
            current_app.logger.warning("Contact page message not sent: %s", result.get("reason"))
            errors["send"] = "Your message could not be sent just now. Please try again in a few minutes."
    sent = request.args.get("sent") == "1"
    return render_template("site/contact.html", form=form, errors=errors, sent=sent, topics=TOPICS,
                           human=human_check.is_human(),
                           message_limit=MESSAGE_LIMIT, plan=plan, address=current_app.config.get("CONTACT_ADDRESS") or "",
                           hours=current_app.config.get("CONTACT_HOURS") or "",
                           page_title="Contact", **site_context()), (422 if errors else 200)


@bp.route("/contact/check", methods=["GET", "POST"])
def human_check_step():
    """GET: three new shapes to place. POST {token, placed: {shape id: outline id}}: right → {"ok": true};
    wrong → {"ok": false} and the page asks for new shapes."""
    from app.utils import human_check, ratelimit

    ratelimit.check("human")
    if request.method == "GET":
        response = jsonify(human_check.new_check())
        response.headers["Cache-Control"] = "no-store"
        return response
    data = request.get_json(silent=True) or {}
    ok, _ = human_check.passes(data.get("token"), data.get("placed"))
    if not ok:
        return jsonify({"ok": False}), 400
    human_check.mark_human()
    return jsonify({"ok": True})


# ---------------------------------------------------------------- Flora, the chat assistant
def assistant():
    """The assistant with today's prices and this site's links (app/chatbot.py)."""
    from app.chatbot import SiteAssistant
    from app.routes.platform.subscriptions import fee_currency, set_price
    from app.utils.money import price

    cur = fee_currency()
    shown = lambda name: (lambda minor: price(minor, cur) if minor is not None else None)(set_price(name))   # noqa: E731
    prices = {"fee": shown("SUBSCRIPTION_MONTHLY_FEE"), "desktop": shown("DESKTOP_MONTHLY_FEE"),
              "offline": shown("OFFLINE_MONTHLY_FEE"), "personal": shown("PERSONAL_SUBSCRIPTION_MONTHLY_FEE"), "cur": cur}
    links = {"pricing": url_for("site.pricing"), "pricing_faq": url_for("site.pricing") + "#faq",
             "contact_start": url_for("site.contact", about="start"), "contact": url_for("site.contact", about="other"),
             **{f"product:{p['key']}": url_for("site.product", key=p["key"]) for p in PRODUCTS}}
    return SiteAssistant.for_this_site(prices, links, current_app.config.get("CONTACT_PHONE") or "")


def ways_to_reach_us():
    """What Flora gives when she can't answer: our phone, WhatsApp and the Contact page (never our email address)."""
    phone = current_app.config.get("CONTACT_PHONE") or ""
    digits = re.sub(r"\D", "", phone)
    return {"phone": phone,
            "whatsapp": f"https://wa.me/{digits}" if digits else "", "contact": url_for("site.contact", about="other")}


def _pass_on(question, data, translate):
    """"My question is not here": the question, who asks and how to reach them, emailed to the CountWell One team
    together. Never sent without a name and an email or phone: a question nobody can answer back is no use."""
    from app.utils import ratelimit
    from app.utils.mail import send_email

    name = " ".join(str(data.get("name") or "").split())[:120]
    contact = " ".join(str(data.get("contact") or "").split())[:200]
    is_email = bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact))
    digits = re.sub(r"\D", "", contact)
    is_phone = not is_email and 7 <= len(digits) <= 15 and not re.search(r"[^\d\s+()\-.]", contact)
    from app.chatbot import GREETINGS, wants_account, words_of

    only_greeting = name and set(words_of(name)) <= GREETINGS | {"yes", "no", "idea", "nothing", "none", "test", "oui", "non"}
    sentence = bool(re.search(r"[?!@0-9]", name)) or len(name.split()) > 5 or wants_account(name)
    if len(name.replace(" ", "")) < 2 or only_greeting or sentence or not (is_email or is_phone):
        return jsonify({"error": "who", "answer": translate("Please give your name, and an email address or a phone "
                                                              "number, so that we can answer you.")}), 400
    ratelimit.check("chat_mail")
    send_email(inbox(), f"Flora: a question from {name}", reply_to=contact if is_email else None,
               title="A question for the CountWell One team",
               intro=f"{name} asked Flora (the chat on the website) a question she doesn't answer. They were told we "
                     f"answer within 24 hours, by {'email' if is_email else 'phone'}."
                     + (" Reply to this email to answer them." if is_email else ""),
               rows=[("Question", question), ("Name", name), ("Email" if is_email else "Phone", contact)],
               footer_quote=False)
    return jsonify({"passed_on": True, "answer": translate(
        "Thank you, {name}. Your question is with the CountWell One team: we will answer you at {contact} within "
        "24 hours.", name=name.split()[0], contact=contact)})


@bp.route("/chat", methods=["POST"])
def chat():
    """{"question"} → {"answer", "link", "link_label"}, or the question is emailed to us and {"passed_on": true,
    "reach"} comes back. "pass_on": always passed on. {"question", "email"}: the visitor leaves an address."""
    from app.utils import ratelimit
    from app.utils.i18n import LANGUAGES, current as current_lang, translate as page_translate
    from app.utils.mail import send_email

    ratelimit.check("chat")
    data = request.get_json(silent=True) or {}
    question = " ".join(str(data.get("question") or "").split())[:500]
    # Flora speaks the language chosen when she said hello, else the page's
    lang = data.get("lang") if data.get("lang") in LANGUAGES else current_lang()

    def translate(text, **values):
        return page_translate(text, lang, **values)
    email = str(data.get("email") or "").strip()[:200]
    if not question:
        return jsonify({"error": "empty"}), 400
    admin = inbox()
    if email:                                               # "answer me here"
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return jsonify({"answer": translate("That doesn't look like an email address. Please check it.")})
        ratelimit.check("chat_mail")
        send_email(admin, "Flora: please answer a question", reply_to=email, title="A question for Flora",
                   intro=f"Someone asked Flora (the chat on the website) and would like the answer at {email}. "
                         "Reply to this email to answer them.",
                   rows=[("Question", question), ("Their email", email)], footer_quote=False)
        return jsonify({"answer": translate("Thank you. We will answer at {email}.", email=email)})
    helper = assistant()
    if data.get("ai"):                                     # typed freely: the AI when it can, else as before
        return _ai_answer(question, data, helper, translate, lang)
    if helper.is_greeting(question):
        return jsonify({"answer": translate("Hello, I am Flora! Ask me about CountWell One: prices, the Windows app, working without "
                                            "internet, branches, your team …")})
    # "Something else": always passed on, never a guessed answer
    if data.get("pass_on"):
        return _pass_on(question, data, translate)
    known = helper.answer(question, translate=translate)
    if known is not None:
        return jsonify({"answer": known.text, "link": known.link, "link_label": known.link_label})
    ratelimit.check("chat_mail")
    send_email(admin, "Flora: a question she could not answer", title="A question Flora could not answer",
               intro="Someone asked Flora (the chat on the website) something she could not answer. They were given our email, "
                     "phone and the Contact page, and asked to leave their email for the answer.",
               rows=[("Question", question)], footer_quote=False)
    return jsonify({"passed_on": True, "answer": translate("I don't know that one yet, so I have sent your question to the "
                                                           "CountWell One team. Leave your email here for the answer, "
                                                           "or reach us directly:"),
                    "reach": ways_to_reach_us()})


def flora_facts():
    """What Flora may say with the AI (app/flora_ai.py facts): today's prices, how to reach us, the site's paths."""
    from app import flora_ai
    from app.routes.platform.subscriptions import fee_currency, set_price
    from app.utils.money import price

    cur = fee_currency()
    shown = lambda name: (lambda minor: price(minor, cur) if minor else None)(set_price(name))   # noqa: E731
    prices = {"fee": shown("SUBSCRIPTION_MONTHLY_FEE"), "desktop": shown("DESKTOP_MONTHLY_FEE"),
              "offline": shown("OFFLINE_MONTHLY_FEE"), "personal": shown("PERSONAL_SUBSCRIPTION_MONTHLY_FEE"), "cur": cur}
    cfg = current_app.config
    contact = {**ways_to_reach_us(), "hours": cfg.get("CONTACT_HOURS") or "", "address": cfg.get("CONTACT_ADDRESS") or ""}
    links = {"pricing": url_for("site.pricing"), "contact": url_for("site.contact"), "signup": url_for("site.signup")}
    return flora_ai.facts(prices, contact, links, cfg.get("ABOUT_COMPANY") or "")


# What Flora says when she changes language (written in English; the French one is translated)
SWITCHED = {"en": "Of course, let us continue in English. How can I help you?",
            "fr": "Of course, let us continue in French. How can I help you?"}


def _ai_answer(question, data, helper, translate, lang):
    """A free-typed question for the AI; without an answer (or the AI), Flora answers as before or {"ask_who": true}."""
    from app import flora_ai
    from app.utils import ratelimit
    from app.utils.i18n import translate as page_translate

    from app.chatbot import asked_language, wants_account

    def switched(to):                                      # "I only speak English": she goes on in that language
        return jsonify({"switch_lang": to, "answer": page_translate(SWITCHED[to], to)})

    to = asked_language(question, lang)
    if to:
        return switched(to)
    if wants_account(question):                            # "help me create an account": her account questions
        return jsonify({"start_account": True})
    result = None
    if flora_ai.enabled():
        ratelimit.check("chat_ai")
        history = data.get("history") if isinstance(data.get("history"), list) else []
        result = flora_ai.reply(question, history, flora_facts(), lang)
    if result is not None:
        if result.get("start_account"):
            return jsonify({"start_account": True})
        if result.get("switch_lang") in SWITCHED and result["switch_lang"] != lang:
            return switched(result["switch_lang"])
        if result.get("text"):
            reply = {"answer": result["text"], "ai": True}
            page = flora_ai.page_link(result["text"])
            if page:
                key, label = page
                reply.update(link={"pricing": url_for("site.pricing"), "signup": url_for("site.signup"),
                                   "contact": url_for("site.contact", about="other")}[key], link_label=translate(label))
            return jsonify(reply)
        return jsonify({"ask_who": True, "answer": translate("I'm not sure about that one, so I will pass it to the "
                                                             "CountWell One team.")})
    if helper.is_greeting(question):
        return jsonify({"answer": translate("Hello! Ask me anything about CountWell One: prices, the Windows app, "
                                            "working without internet, branches, your team …")})
    known = helper.answer(question, translate=translate)
    if known is not None:
        return jsonify({"answer": known.text, "link": known.link, "link_label": known.link_label})
    return jsonify({"ask_who": True, "answer": translate("I don't know that one yet, so I will pass it to the "
                                                         "CountWell One team.")})


# Flora's own words on the page (js/site-chat.js), in English; translated for the page (app/translations)
FLORA_WORDS = {
    "thanks_see": "Thanks. Do you want to see what I can help you with?",
    "here_list": "Here is the list:",
    "hello_account": "Hello, I am Flora, the CountWell One assistant. Let us ask for your account.",
    "bye": "Thank you for coming. If you need me later, I am here.", "see_help": "See what you can help me with",
    "create": "Help me create an account", "more": "More questions", "other": "My question is not here",
    "back": "Back to the questions", "again": "Anything else?", "others": "See the other questions",
    "pricing_seen": "Before we start: have you looked at the prices page?", "yes": "Yes", "no": "No",
    "see_prices": "Please have a look at the prices first, then come back to me.", "prices": "See the prices",
    "which_kind": "Is the account for a business, or for you personally?",
    "skip": "Choose one for me", "another": "Another currency", "type_currency": "Type its 3-letter code, like RWF.",
    "check": "Here is what I will send. Is everything right?", "send_it": "Yes, send it",
    "start_again": "No, start again", "starting_again": "No problem. Let's start again.",
    "sending": "Sending…", "chosen_by_us": "(we choose)",
    "ask_other": "Type your question, and I will pass it to the CountWell One team.",
    "ask_anything": "Ask me anything…", "ask_ai": "Ask me anything",
    "ask_ai_intro": "Of course. Type your question about CountWell One.",
    "your_email": "Your email", "no_thanks": "No, thank you",
    "who_asks": "Thank you. So that we can answer you: what is your name?", "your_name": "Your name",
    "not_sent": "No problem: your question was not sent. Ask me something else, or write to us on the Contact page.",
    "ask_other_who": "Thank you. I will pass your question to the CountWell One team. So that we can answer "
                     "you: what is your name?",
    "reach_you": "And your email or phone number, {name}? We will answer you there.",
    "email_or_phone": "Email or phone number", "bad_name": "Please write your name, like Jean Habimana.",
    "bad_contact": "Please give an email address or a phone number with its digits, like +250 788 123 456.",
    "bad_email": "That doesn't look like an email address. Please check it.",
    "bad_phone": "Please give a phone number with its digits, like +250 788 123 456.",
    "bad_currency": "Please pick one of the currencies offered.", "bad_answer": "Please answer this one.",
    "typing": "Typing…", "fail": "Something went wrong. Please try again.",
    "many": "Too many questions for now. Please try again in a few minutes.",
    "call": "Call", "whatsapp": "WhatsApp", "contact": "Contact page",
    "code_here": "6-digit code", "resend": "Send the code again", "change_email": "Change the email",
    "checking": "Checking…"
}


def flora_for_the_page():
    """What js/site-chat.js needs, in the page's language: her menu of questions, the account questions and her words."""
    from app import flora_ai
    from app.chatbot import ACCOUNT_KINDS, account_questions_for_the_page
    from app.utils.i18n import LANGUAGES, current as current_lang, translate

    helper = assistant()
    questions = [item.question for item in helper.known]
    return {
        "ai": flora_ai.enabled(),                 # free typing answered by the AI (else: passed on to the team)
        "menu": questions[:8], "more": questions[8:],
        "kinds": [[key, translate(words)] for key, words in ACCOUNT_KINDS],
        "accounts": {kind: account_questions_for_the_page(kind, translate) for kind, _ in ACCOUNT_KINDS},
        "pricing": url_for("site.pricing"), "contact": url_for("site.contact", about="other"),
        "urls": {"ask": url_for("site.chat"), "account": url_for("site.chat_account"),
                 "code": url_for("site.chat_account_code"), "resend": url_for("site.chat_account_resend")},
        "words": {key: translate(text) for key, text in FLORA_WORDS.items()},
        # her words, list and account questions in every language: the visitor picks one when she says hello
        "lang": current_lang(),
        "words_by_lang": {lang: {key: translate(text, lang) for key, text in FLORA_WORDS.items()} for lang in LANGUAGES},
        "menu_by_lang": {lang: [translate(q, lang) for q in questions] for lang in LANGUAGES},
        "kinds_by_lang": {lang: [[key, translate(words, lang)] for key, words in ACCOUNT_KINDS] for lang in LANGUAGES},
        "accounts_by_lang": {lang: {kind: account_questions_for_the_page(kind, lambda t, _l=lang: translate(t, _l))
                                    for kind, _ in ACCOUNT_KINDS} for lang in LANGUAGES},
        # the first words, before a language is chosen: in both (\n between them)
        "hello": "Bonjour, I am Flora, the CountWell One AI assistant. Please choose a language of your choice.",
        "languages": [["en", "English"], ["fr", "French"]],
    }


CODE_MINUTES = 15          # how long the code emailed by Flora works
CODE_TRIES = 5             # wrong codes before the request is forgotten
CODE_SENDS = 3             # codes one request may send (the first and two "Send it again")
PENDING = "flora_account"  # the request waiting for its code, in the visitor's session


def _code_hash(code):
    import hashlib
    import hmac

    return hmac.new(current_app.config["SECRET_KEY"].encode(), f"flora:{code}".encode(), hashlib.sha256).hexdigest()


def _send_code(pending):
    """A new 6-digit code to the email they gave (only its fingerprint is kept: the session can be read)."""
    import secrets
    import time

    from app.utils.i18n import translate
    from app.utils.mail import send_email

    code = f"{secrets.randbelow(10 ** 6):06d}"
    pending.update(hash=_code_hash(code), expires=time.time() + CODE_MINUTES * 60, tries=0,
                   sends=pending.get("sends", 0) + 1)
    session[PENDING] = pending
    # wait=True: sent now and the real answer from the mail server (a wrong address or a mail problem is said in the chat)
    return send_email(pending["email"], translate("Your CountWell One code: {code}", code=code), wait=True, tone="security",
               title=translate("Confirm your email"),
               intro=translate("You asked Flora, on the CountWell One website, for an account. Type this code in the chat "
                               "to confirm that this email is yours:"),
               rows=[(translate("Code"), code, True)],
               note=translate("It works for {minutes} minutes. Didn't ask for an account? Ignore this email: nothing "
                              "is sent without the code.", minutes=CODE_MINUTES), footer_quote=False)


def _failed(result):
    """The mail server refused or couldn't be reached (email switched off on a computer, as in tests: not a failure)."""
    return result["sent"] is False and bool(current_app.config.get("MAIL_SERVER"))


@bp.route("/chat/account", methods=["POST"])
def chat_account():
    """Flora's "Help me create an account": checked, then a code goes to the email given; the request reaches us
    only once it is typed. → {"verify": true, "message"} or {"ok": false, "problems"}."""
    from app.chatbot import check_account_request
    from app.models import Business
    from app.utils import ratelimit
    from app.utils.i18n import translate

    ratelimit.check("chat")
    data = request.get_json(silent=True) or {}
    kind = data.get("kind")
    clean, problems = check_account_request(kind, data.get("details"))
    if not problems and kind == "business" and clean.get("business_username") \
            and Business.query.filter_by(username=clean["business_username"]).first():     # looked at once the rest is right
        problems["business_username"] = "That username is taken. Pick another, or let us choose one."
    if problems:
        return jsonify({"ok": False, "problems": {key: translate(text) for key, text in problems.items()}}), 422
    ratelimit.check("chat_mail")
    email = clean.get("admin_email") or clean.get("email")
    sent = _send_code({"kind": kind, "details": clean, "email": email})
    if _failed(sent):
        session.pop(PENDING, None)
        current_app.logger.error("Flora: the code to %s was not sent: %s", email, sent.get("reason"))
        return jsonify({"ok": False, "problems": {"admin_email" if kind == "business" else "email": translate(
            "I couldn't send an email to that address. Please check it, or try again in a minute.")}}), 422
    return jsonify({"ok": False, "verify": True, "email": email, "message": translate(
        "I sent a 6-digit code to {email}. Type it here to confirm your email. (Check your spam folder too.)", email=email)})


@bp.route("/chat/account/code", methods=["POST"])
def chat_account_code():
    """{"code": "123456"} → the request goes to the team ({"ok": true, "message"}), or what is wrong
    ({"ok": false, "problem", "restart": true when the request is forgotten})."""
    import hmac
    import time

    from app.utils import ratelimit
    from app.utils.i18n import translate

    ratelimit.check("code")
    pending = session.get(PENDING)
    if not pending:
        return jsonify({"ok": False, "restart": True, "problem": translate("Let's start again: I don't have your details any more.")}), 400
    if time.time() > pending.get("expires", 0):
        return jsonify({"ok": False, "expired": True, "problem": translate("That code has expired. Tap Send the code again.")}), 400
    typed = "".join(ch for ch in str((request.get_json(silent=True) or {}).get("code") or "") if ch.isdigit())
    if not hmac.compare_digest(_code_hash(typed), pending["hash"]):
        pending["tries"] = pending.get("tries", 0) + 1
        if pending["tries"] >= CODE_TRIES:
            session.pop(PENDING, None)
            return jsonify({"ok": False, "restart": True, "problem": translate(
                "That code is wrong too many times, so nothing was sent. You can start again.")}), 400
        session[PENDING] = pending
        return jsonify({"ok": False, "problem": translate("That code is not right. Check the email and type the 6 digits again.")}), 400
    session.pop(PENDING, None)
    return jsonify({"ok": True, "message": _send_account_request(pending["kind"], pending["details"])})


@bp.route("/chat/account/resend", methods=["POST"])
def chat_account_resend():
    from app.utils import ratelimit
    from app.utils.i18n import translate

    ratelimit.check("chat_mail")
    pending = session.get(PENDING)
    if not pending:
        return jsonify({"ok": False, "restart": True, "problem": translate("Let's start again: I don't have your details any more.")}), 400
    if pending.get("sends", 0) >= CODE_SENDS:
        return jsonify({"ok": False, "problem": translate("I already sent {n} codes. Check your spam folder, or change the email.", n=CODE_SENDS)}), 400
    if _failed(_send_code(pending)):
        return jsonify({"ok": False, "problem": translate(
            "I couldn't send an email to that address. Please check it, or try again in a minute.")}), 400
    return jsonify({"ok": True, "message": translate("A new code is on its way to {email}.", email=pending["email"])})


def _send_account_request(kind, clean):
    """The confirmed request, emailed to the platform's administrator (Reply-To the person). Returns what Flora says."""
    from app.chatbot import ACCOUNT_QUESTIONS, EXTRAS
    from app.utils.i18n import translate
    from app.utils.mail import send_email

    who = clean.get("admin_name") or clean.get("name")
    email = clean.get("admin_email") or clean.get("email")
    shown = dict(clean, extras=dict(EXTRAS).get(clean.get("extras"), clean.get("extras")))
    rows = [(q.label, shown.get(q.key) or "(we choose)") for q in ACCOUNT_QUESTIONS[kind]]
    what = "business" if kind == "business" else "CountWell Personal"
    send_email(inbox(), f"New {what} account request: {clean.get('business_name') or who}",
               reply_to=email, title=f"A new {what} account, asked for through Flora",
               intro=f"{who} asked Flora (the chat on the website) for a {what} account, after looking at the prices. "
                     "Their email is confirmed: they typed the code sent to it. "
                     "Create it in the platform, then reply to this email. They were told to expect an answer within 24 hours.",
               rows=rows, button=("Open the platform", url_for("platform.index")), footer_quote=False)
    return translate(
        "Thank you, {name}. Your email is confirmed and your details are with the CountWell One team. Please allow up "
        "to 24 hours: we will email you at {email} with what comes next.", name=who, email=email)
