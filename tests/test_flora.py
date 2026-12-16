"""Flora, the chat assistant on the public pages (app/chatbot.py, /chat): answers what the public pages say, and
passes the rest to the platform's administrator with our email, phone and the Contact page."""
from app.chatbot import SiteAssistant, words_of


def ask(client, question, **more):
    return client.post("/chat", json={"question": question, **more})


def test_she_matches_questions_by_their_words():
    flora = SiteAssistant.for_this_site({"fee": "10", "desktop": "5", "offline": "3", "personal": "5", "cur": "USD"})
    for question, expected in [("how much is it?", "How much does it cost?"), ("Combien ça coûte ?", "How much does it cost?"),
                               ("does it work offline", "Does it work without internet?"),
                               ("can my employees see profit", "Can my staff see my profit?"),
                               ("I have 3 shops", "What is Branches?"), ("how do I pay with momo", "How do I pay?"),
                               ("can I export to excel", "What is Money & profit?")]:
        assert flora.best_match(question)[0].question == expected, question
    for question in ("do you integrate with QuickBooks?", "what is the weather"):
        assert flora.best_match(question)[0] is None, question
    assert words_of("Sales, RECEIPTS & café") == {"sale", "receipt", "cafe"}
    assert flora.is_greeting("Hello!") and not flora.is_greeting("hello, how much is it?")


def test_she_answers_with_the_real_prices_and_a_link(app, client):
    reply = ask(client, "How much does it cost?").get_json()
    assert f"{app.config['SUBSCRIPTION_MONTHLY_FEE']} USD a month" in reply["answer"] and reply["link"] == "/pricing"
    assert ask(client, "can my staff see the profit?").get_json()["answer"].startswith("No. Staff record orders")


def test_she_says_hello_without_bothering_anyone(app, client):
    before = len(app.extensions.get("mail_outbox", []))
    assert "Flora" in ask(client, "Hello").get_json()["answer"]
    assert len(app.extensions.get("mail_outbox", [])) == before


def test_a_question_she_cannot_answer_goes_to_the_administrator(app, client):
    reply = ask(client, "Do you integrate with QuickBooks?").get_json()
    assert reply["passed_on"] and reply["reach"]["contact"].startswith("/contact") and "email" not in reply["reach"]
    sent = app.extensions["mail_outbox"][-1]
    assert sent["to"] == app.config["PLATFORM_ADMIN_EMAIL"] and "QuickBooks" in sent["text"]
    thanks = ask(client, "Do you integrate with QuickBooks?", email="jean@example.com").get_json()
    assert "jean@example.com" in thanks["answer"]
    follow = app.extensions["mail_outbox"][-1]
    assert follow["reply_to"] == "jean@example.com" and "QuickBooks" in follow["text"]
    assert "check it" in ask(client, "QuickBooks?", email="not-an-address").get_json()["answer"]


def test_every_public_page_has_flora_and_no_floating_whatsapp(client):
    for path in ("/", "/pricing", "/contact", "/product/stock"):
        page = client.get(path).get_data(as_text=True)
        assert "data-flora" in page and "site-chat.js" in page and 'class="lp-wa"' not in page, path
        assert "Help me create an account" in page and "How much does it cost?" in page
        assert 'data-chat-form hidden' in page                     # no typing until Flora asks for something typed


def test_the_plan_from_the_pricing_page_goes_into_the_message(client):
    plan = "The plan I chose:\nCountWell Business: 10 USD / month\nFor 3 months: 30 USD\n<script>x</script>"
    page = client.get("/contact", query_string={"about": "start", "bill": plan}).get_data(as_text=True)
    assert "CountWell Business: 10 USD / month" in page and "already in your message" in page
    assert "<script>x" not in page and "&lt;script" not in page                   # only plain words are kept


BUSINESS = {"business_name": "One Transport LTD", "business_username": "onetransport", "admin_name": "Jean Habimana",
            "admin_email": "Jean@Example.com", "phone": "+250 788 123 456", "currency": "rwf", "extras": "desktop"}


def emailed_code(app, to):
    import re as _re

    mail = next(m for m in reversed(app.extensions["mail_outbox"]) if m["to"] == to)
    return _re.search(r": (\d{6})$", mail["subject"]).group(1)


def test_an_account_request_is_emailed_to_the_administrator(app, client):
    reply = client.post("/chat/account", json={"kind": "business", "details": BUSINESS}).get_json()
    assert reply["verify"] and not reply["ok"] and "jean@example.com" in reply["message"]     # a code first
    admin = app.config["PLATFORM_ADMIN_EMAIL"]
    assert not any(m["to"] == admin for m in app.extensions["mail_outbox"])          # nothing to the team yet
    code = emailed_code(app, "jean@example.com")
    wrong = "000000" if code != "000000" else "111111"
    res = client.post("/chat/account/code", json={"code": wrong})
    assert res.status_code == 400 and not res.get_json()["ok"]
    reply = client.post("/chat/account/code", json={"code": code}).get_json()
    assert reply["ok"] and "24 hours" in reply["message"] and "confirmed" in reply["message"]
    sent = app.extensions["mail_outbox"][-1]
    assert sent["to"] == app.config["PLATFORM_ADMIN_EMAIL"] and sent["reply_to"] == "jean@example.com"
    for shown in ("One Transport LTD", "onetransport", "Jean Habimana", "+250 788 123 456", "RWF", "With the Windows app"):
        assert shown in sent["text"], shown


def test_an_account_request_is_checked_like_the_platform_checks_it(app, client, make_user):
    make_user()                                                      # Kigali Retail: username kigaliretail
    wrong = dict(BUSINESS, admin_email="jean-at-example", currency="XYZ", business_username="kigaliretail")
    problems = client.post("/chat/account", json={"kind": "business", "details": wrong}).get_json()["problems"]
    assert set(problems) == {"admin_email", "currency"}             # (the username is looked at once the rest is right)
    taken = client.post("/chat/account", json={"kind": "business", "details": dict(BUSINESS, business_username="kigaliretail")})
    assert taken.status_code == 422 and "taken" in taken.get_json()["problems"]["business_username"]
    person = {"name": "Jean Habimana", "email": "jean@example.com", "phone": "0788123456", "currency": "USD", "username": "jean2"}
    assert "username" in client.post("/chat/account", json={"kind": "personal", "details": person}).get_json()["problems"]
    person["username"] = ""                                          # "Choose one for me"
    assert client.post("/chat/account", json={"kind": "personal", "details": person}).get_json()["verify"]
    assert client.post("/chat/account", json={"kind": "shop", "details": {}}).status_code == 422


def test_something_else_is_sent_with_who_asks_and_how_to_reach_them(app, client):
    """After "My question is not here": the question goes to the team with the person's name and their email or phone
    (never a guessed answer — "how much" is not always about prices — and never without someone to answer)."""
    question = "If you want the answers further to the right, tell me how much."
    before = len(app.extensions.get("mail_outbox", []))
    res = client.post("/chat", json={"question": question, "pass_on": True})
    assert res.status_code == 400 and len(app.extensions.get("mail_outbox", [])) == before       # nobody to answer: not sent
    res = client.post("/chat", json={"question": question, "pass_on": True, "name": "Jean Habimana", "contact": "hello"})
    assert res.status_code == 400 and len(app.extensions.get("mail_outbox", [])) == before

    reply = client.post("/chat", json={"question": question, "pass_on": True, "name": "Jean Habimana",
                                       "contact": "jean@example.com"}).get_json()
    assert reply["passed_on"] is True and "USD a month" not in reply["answer"] and "24 hours" in reply["answer"]
    sent = app.extensions["mail_outbox"][-1]
    assert "further to the right" in sent["text"] and "Jean Habimana" in sent["text"] and sent["reply_to"] == "jean@example.com"

    reply = client.post("/chat", json={"question": "Do you sell printers?", "pass_on": True, "name": "Jean Habimana",
                                       "contact": "+250 788 123 456"}).get_json()
    sent = app.extensions["mail_outbox"][-1]
    assert reply["passed_on"] and "+250 788 123 456" in sent["text"] and not sent.get("reply_to")


# ---------------------------------------------------------------- Flora with AI (app/flora_ai.py, Gemini's free tier)
import json as _json  # noqa: E402
import urllib.error  # noqa: E402

from app import flora_ai  # noqa: E402


def _flora(client):
    page = client.get("/contact").get_data(as_text=True)
    return _json.loads(page.split("data-flora>", 1)[1].split("</script>", 1)[0])


def test_without_a_key_free_typing_answers_as_before_and_sends_nothing(app, client):
    """No GEMINI_API_KEY: no AI. A typed question gets a known answer, or Flora asks who is asking (never an email
    without a name and a way to answer)."""
    assert _flora(client)["ai"] is False
    sent = len(app.extensions.get("mail_outbox", []))
    known = ask(client, "how much does it cost?", ai=True).get_json()
    assert "first month is free" in known["answer"] and not known.get("ask_who")
    unknown = ask(client, "Do you integrate with QuickBooks?", ai=True).get_json()
    assert unknown["ask_who"] is True
    assert len(app.extensions.get("mail_outbox", [])) == sent


def test_with_a_key_the_ai_answers_from_the_facts_only(app, client, monkeypatch):
    app.config["GEMINI_API_KEY"] = "test-key"
    seen = {}

    def fake_post(url, body, key):
        seen.update(url=url, body=body, key=key)
        return {"candidates": [{"content": {"parts": [{"text": "Yes! The **Windows app** keeps selling offline."}]}}]}
    monkeypatch.setattr(flora_ai, "_post", fake_post)
    assert _flora(client)["ai"] is True

    history = [{"role": "user", "text": "Hi"}, {"role": "model", "text": "Hello! How can I help?"}]
    reply = ask(client, "Can I sell without internet?", ai=True, history=history).get_json()
    assert reply == {"answer": "Yes! The Windows app keeps selling offline.", "ai": True}          # no markdown marks
    assert seen["key"] == "test-key" and "gemini" in seen["url"]
    rules = seen["body"]["systemInstruction"]["parts"][0]["text"]
    assert "Use ONLY the facts below" in rules and "PASS_ON" in rules
    assert "CountWell Business: 10 USD a month" in rules and "/contact" in rules and "/signup" in rules
    assert "@" not in rules.split("THE FACTS:", 1)[1].replace("Our email address is never given", "")   # never our email
    turns = seen["body"]["contents"]
    assert [t["role"] for t in turns] == ["user", "model", "user"] and turns[-1]["parts"][0]["text"] == "Can I sell without internet?"


def test_when_the_facts_dont_say_she_asks_who_is_asking(app, client, monkeypatch):
    app.config["GEMINI_API_KEY"] = "test-key"
    monkeypatch.setattr(flora_ai, "_post", lambda url, body, key: {
        "candidates": [{"content": {"parts": [{"text": "PASS_ON"}]}}]})
    sent = len(app.extensions.get("mail_outbox", []))
    reply = ask(client, "Can you build me a website too?", ai=True).get_json()
    assert reply["ask_who"] is True and "PASS_ON" not in reply["answer"]
    assert len(app.extensions.get("mail_outbox", [])) == sent                  # sent only with a name and a contact


def test_when_the_ai_cannot_answer_now_she_answers_as_before(app, client, monkeypatch):
    """The free limit reached (429), a wrong key, a slow answer: Flora carries on without the AI."""
    app.config["GEMINI_API_KEY"] = "test-key"

    def limit(url, body, key):
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
    monkeypatch.setattr(flora_ai, "_post", limit)
    assert "first month is free" in ask(client, "how much does it cost?", ai=True).get_json()["answer"]

    def slow(url, body, key):
        raise TimeoutError()
    monkeypatch.setattr(flora_ai, "_post", slow)
    assert ask(client, "Do you integrate with QuickBooks?", ai=True).get_json()["ask_who"] is True


def test_a_price_not_set_is_never_given_by_the_ai(app):
    with app.test_request_context():
        from app.routes.site import flora_facts
        app.config["SUBSCRIPTION_MONTHLY_FEE"] = ""
        text = flora_facts()
    assert "CountWell Business: not published" in text


def test_how_to_reach_us_is_answered_even_without_the_ai(app, client):
    """"whatsapp?" (even typed "what'sapp?") gets our phone, WhatsApp and the Contact page — never our email."""
    app.config["CONTACT_PHONE"] = "+250 788 123 456"
    for question in ("whatsapp?", "what'sapp?", "how can I call you"):
        reply = ask(client, question, ai=True).get_json()
        assert "+250 788 123 456" in reply["answer"] and reply["link"].startswith("/contact"), question


def test_a_greeting_is_not_a_name(app, client):
    sent = len(app.extensions.get("mail_outbox", []))
    for name in ("Hi", "hello", "No idea"):
        res = client.post("/chat", json={"question": "Can you build websites?", "pass_on": True, "name": name,
                                         "contact": "jean@example.com"})
        assert res.status_code == 400, name
    assert len(app.extensions.get("mail_outbox", [])) == sent


def test_a_model_google_no_longer_has_is_skipped(app, client, monkeypatch):
    app.config["GEMINI_API_KEY"] = "test-key"
    tried = []

    def fake_post(url, body, key):
        tried.append(url.split("/models/")[1].split(":")[0])
        if len(tried) == 1:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return {"candidates": [{"content": {"parts": [{"text": "Hello from the next model."}]}}]}
    monkeypatch.setattr(flora_ai, "_post", fake_post)
    assert ask(client, "Hello there, what is it?", ai=True).get_json()["answer"] == "Hello from the next model."
    assert tried == list(flora_ai.MODELS[:2])   # (the first one "gone", the next answers)


def test_asking_for_an_account_in_words_starts_her_account_questions(app, client, monkeypatch):
    """Typed instead of tapped ("Help me create account", "can you help me crate account?"): the account questions,
    with or without the AI — never passed to the team as an unknown question."""
    from app.chatbot import wants_account

    for text in ("Help me create account", "can you help me crate account?", "I want to open an account",
                 "Je veux créer un compte", "sign up"):
        assert wants_account(text), text
    for text in ("How much does an account cost per person?", "Jean Habimana", "Can I see my account balance offline?"):
        assert not wants_account(text), text
    assert ask(client, "Help me create account", ai=True).get_json() == {"start_account": True}

    app.config["GEMINI_API_KEY"] = "test-key"
    monkeypatch.setattr(flora_ai, "_post", lambda url, body, key: {
        "candidates": [{"content": {"parts": [{"text": "START_ACCOUNT"}]}}]})
    assert ask(client, "Could you set me up?", ai=True).get_json() == {"start_account": True}


def test_the_ai_names_a_page_and_the_page_shows_a_button(app, client, monkeypatch):
    app.config["GEMINI_API_KEY"] = "test-key"
    monkeypatch.setattr(flora_ai, "_post", lambda url, body, key: {"candidates": [{"content": {"parts": [{"text":
        "You can ask us on our Contact page at /contact, or on WhatsApp."}]}}]})
    reply = ask(client, "How do I talk to you?", ai=True).get_json()
    assert "/contact" not in reply["answer"] and reply["answer"].startswith("You can ask us on our Contact page")
    assert reply["link"].startswith("/contact") and reply["link_label"] == "Contact page"


def test_a_sentence_is_not_a_name(app, client):
    res = client.post("/chat", json={"question": "Can you build websites?", "pass_on": True,
                                     "name": "Help me create account", "contact": "jean@example.com"})
    assert res.status_code == 400


def test_questions_about_the_company_are_not_off_topic(app):
    """"Who created it and when?" is about CountWell One: answered from the facts, or passed on — never "I can only
    help with CountWell One"."""
    rules = flora_ai.instructions("facts", "en")
    assert "who made it, when" in rules and "is NOT off-topic" in rules
    assert "Questions about you, Flora, are welcome" in rules and "never invent one" in rules


def test_what_flora_says_about_the_company_is_set_on_the_platform(app, client, monkeypatch):
    """Platform → Settings → About CountWell One: kept in the database (never in a file), given to Flora's AI."""
    from tests.test_platform import platform_sign_in
    from tests.test_platform_settings import FORM

    platform_sign_in(client)
    assert 'name="ABOUT_COMPANY"' in client.get("/altar/settings").get_data(as_text=True)
    about = "Made by Jean Habimana in Kigali, throughout 2026."
    assert client.post("/altar/settings", data=dict(FORM, ABOUT_COMPANY=about)).status_code == 302
    app.config["GEMINI_API_KEY"] = "test-key"
    seen = {}

    def fake_post(url, body, key):
        seen["rules"] = body["systemInstruction"]["parts"][0]["text"]
        return {"candidates": [{"content": {"parts": [{"text": "Jean Habimana made it in 2026."}]}}]}
    monkeypatch.setattr(flora_ai, "_post", fake_post)
    assert ask(client, "Who created it and when?", ai=True).get_json()["answer"] == "Jean Habimana made it in 2026."
    assert "ABOUT THE COMPANY" in seen["rules"] and about in seen["rules"]


def test_the_visitor_picks_the_language_and_flora_keeps_to_it(app, client, monkeypatch):
    """Flora says hello in both languages and the visitor picks one: her answers (AI or not), her words, her list and
    the account questions are then in it."""
    page = _flora(client)
    assert [code for code, _ in page["languages"]] == ["en", "fr"]
    assert page["words_by_lang"]["fr"]["yes"] != page["words_by_lang"]["en"]["yes"]
    assert set(page["menu_by_lang"]) == {"en", "fr"} and set(page["accounts_by_lang"]["fr"]) == {"business", "personal"}

    app.config["GEMINI_API_KEY"] = "test-key"
    asked = []

    def fake_post(url, body, key):
        asked.append(body["systemInstruction"]["parts"][0]["text"].split("- Answer in ", 1)[1].split(":", 1)[0])
        return {"candidates": [{"content": {"parts": [{"text": "D'accord."}]}}]}
    monkeypatch.setattr(flora_ai, "_post", fake_post)
    ask(client, "What is it?", ai=True, lang="fr")
    ask(client, "Qu'est-ce que c'est ?", ai=True, lang="en")
    assert asked == ["French", "English"]                                     # the choice, never a guess


def test_flora_says_she_is_an_ai(client):
    page = client.get("/contact").get_data(as_text=True)
    assert "CountWell AI assistant" in page
    flora = _flora(client)
    assert flora["hello"].startswith("Bonjour, I am Flora, the CountWell One AI assistant.")
    assert flora["languages"] == [["en", "English"], ["fr", "French"]]


def test_she_changes_language_when_asked_mid_conversation(app, client, monkeypatch):
    """French chosen, then "I only speak English": she goes on in English (and back), with or without the AI; a
    question about the app's languages is not a wish to switch."""
    from app.chatbot import asked_language

    reply = ask(client, "I only speak English", ai=True, lang="fr").get_json()
    assert reply == {"switch_lang": "en", "answer": "Of course, let us continue in English. How can I help you?"}
    reply = ask(client, "en français s'il vous plaît", ai=True, lang="en").get_json()
    assert reply["switch_lang"] == "fr" and reply["answer"].startswith("Bien sûr, continuons en français")
    assert asked_language("Is CountWell available in French?", "en") is None
    assert asked_language("I only speak English", "en") is None                     # already English: nothing to do

    app.config["GEMINI_API_KEY"] = "test-key"                                       # said another way: the AI asks
    monkeypatch.setattr(flora_ai, "_post", lambda url, body, key: {
        "candidates": [{"content": {"parts": [{"text": "SWITCH_TO_EN"}]}}]})
    reply = ask(client, "Parlez-vous anglais ?", ai=True, lang="fr").get_json()
    assert reply["switch_lang"] == "en" and "SWITCH_TO" not in reply["answer"]


def test_a_wrong_email_or_a_visitor_playing_never_reaches_the_team(app, client):
    client.post("/chat/account", json={"kind": "business", "details": BUSINESS})
    admin = app.config["PLATFORM_ADMIN_EMAIL"]
    code = emailed_code(app, "jean@example.com")
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(4):
        assert not client.post("/chat/account/code", json={"code": wrong}).get_json().get("restart")
    assert client.post("/chat/account/code", json={"code": wrong}).get_json()["restart"]     # 5 wrong: forgotten
    assert client.post("/chat/account/code", json={"code": code}).get_json()["restart"]      # even the right one now
    assert not any(m["to"] == admin for m in app.extensions["mail_outbox"])

    client.post("/chat/account", json={"kind": "business", "details": BUSINESS})
    first = emailed_code(app, "jean@example.com")
    assert client.post("/chat/account/resend").get_json()["ok"]
    second = emailed_code(app, "jean@example.com")
    if first != second:
        assert not client.post("/chat/account/code", json={"code": first}).get_json()["ok"]  # only the newest works
    assert client.post("/chat/account/code", json={"code": second}).get_json()["ok"]
    assert sum(m["to"] == admin for m in app.extensions["mail_outbox"]) == 1


def test_a_code_the_mail_server_refuses_is_said_in_the_chat(app, client, monkeypatch):
    from app.utils import mail

    app.config.update(MAIL_SERVER="smtp.example.com", MAIL_ASYNC=False)
    monkeypatch.setattr(mail, "_deliver", lambda settings, msg: (False, "The email address was refused."))
    res = client.post("/chat/account", json={"kind": "business", "details": BUSINESS})
    assert res.status_code == 422 and "couldn't send an email" in res.get_json()["problems"]["admin_email"]
    assert client.post("/chat/account/code", json={"code": "123456"}).get_json()["restart"]   # nothing waiting
