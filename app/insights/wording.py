"""AI suggests: the words around the numbers. built_in() sentences are always available; ai_words() lets Gemini
write sentences with {placeholders} only. check() refuses any digit of its own or unknown placeholder (the built-in
sentence is used instead); fill() puts the numbers in last. Names are never sent to Gemini."""
import json
import re

# ---- built-in words --------------------------------------------------------------------------------------------
# kind: (titles, sentences): the first title whose placeholders all exist; each sentence when its placeholders exist
# (a tuple: the first version that can be filled).
TEMPLATES = {
    "keep_recording": (["Keep recording"], [
        "These suggestions use {data_days} of history.",
        "From 30 days they use your own spending habits, and from 90 days they also follow trends."]),
    "stop_overspending": (["Stop spending more than you earn"], [
        "Over the last {pace_days} you spent {overspend} a month more than you earned.",
        "Cutting {breakeven_cut_pct} of your flexible spending ({flexible_month} a month) would balance it."]),
    "pay_credit": (["Pay off your credit cards first"], [
        "You owe {credit_owed} on credit cards.",
        "Card interest is usually much higher than anything savings earn, so paying it down comes first."]),
    "loan_overdue": (["Settle the overdue loan with {loan_first}"], [
        "It is past its due date and {loan_first_left} is still to repay.",
        "Overdue loans come before everything else except credit cards."]),
    "loan_order": (["Repay {loan_first} first"], [
        "It costs about {loan_first_rate} a year, with {loan_first_left} still to repay.",
        "When you have money to spare, this is the loan where it saves the most."]),
    "collect_lent": (["Ask for money you lent back"], [
        "{lent_late_total} you lent is past its due date.",
        "Asking for it now puts it back towards your savings."]),
    "build_cushion": (["Build a cash cushion"], [
        "Your cash covers {cushion_months} of essential spending.",
        "A cushion of three months is {cushion_target}: {cushion_gap} more to put aside.",
        "At your current pace that takes about {cushion_eta_months}."]),
    "goal_eta": (["When you reach your goal"], [
        "At {pace} a month you reach your goal around {eta}.",
        "Going by how your weeks vary, between {eta_early} and {eta_late}."]),
    "goal_on_track": (["You are on track"], [
        "Reaching your goal by {target} needs {needed_pace} a month and you save {pace}: {ahead_by} a month to spare."]),
    "goal_plan": (["How to reach it by {target}", "How to reach it sooner"], [
        "To get there in {target_months} you need {needed_pace} a month. You save {pace} now, {pace_gap} short.",
        "Cutting {plan_cut_pct} of your flexible spending ({flexible_month} a month) closes the gap.",
        "Realistic cuts save at most {plan_max_cuts} a month, so you would also need {plan_extra_income} more income "
        "each month."]),
    "goal_cut": (["Spend less on {category}"], [
        "You spend {month} a month on it.",
        ("Cutting {pct} saves {saves} a month and brings your goal to {eta}, {sooner} sooner.",
         "Cutting {pct} saves {saves} a month and brings your goal to {eta}.")]),
    "goal_reached": (["You reached your goal"], [
        "Mark it completed on the Goal page and set your next one."]),
    "goal_stalled": (["Your goal is on hold"], [
        "You have {goal_left} to go, but your pace is {pace} a month.",
        "Record more income or spend less to start the clock."]),
    "savings_rate": (["Keep more of what you earn"], [
        "You keep {savings_rate} of your income.",
        "Keeping {savings_rate_target} means {savings_rate_extra} more each month."]),
    "set_goal": (["Set a goal"], [
        "A goal turns these numbers into a date. Set one on the Goal page and the suggestions will plan how to "
        "reach it."]),
    "trim_category": (["Trim {category}"], [
        "You spend {month} a month on it.",
        "Cutting {pct} saves {saves} a month, {year} a year."]),
    "review_recurring": (["Review your repeating costs"], [
        "Repeating expenses take {recurring_month} a month, {recurring_share} of your income.",
        "Check which ones you still use."]),
    "spending_rising": (["Your spending is rising"], [
        "Over {trend_months} full months your spending grew by about {spend_rise} a month, {spend_rise_pct} of a "
        "typical month."]),
    "oneoffs": (["Some large one-off expenses"], [
        "Unusually large expenses ({oneoff_total} in all) are inside your pace.",
        "Without them you would save {pace_without} a month."]),
    # ---- CountWell Business (app/insights/business.py)
    "keep_recording_b": (["Keep recording"], [
        "These suggestions use {data_days} of history.",
        "From 30 days they use your own sales, and from 90 days they also follow trends."]),
    "losing_money": (["Sales don't cover your costs yet"], [
        "Over the last {window_days} the business lost {loss_month} a month.",
        ("With a gross margin of {gross_margin} and today's salaries of {payroll_now} a month, it needs "
         "{breakeven_sales} of sales a month to break even: {sales_gap} more than now.",
         "With a gross margin of {gross_margin}, it needs {breakeven_sales} of sales a month to break even: "
         "{sales_gap} more than now.")]),
    "losing_money_margin": (["The business is losing money"], [
        "Over the last {window_days} it lost {loss_month} a month, with a gross margin of {gross_margin}.",
        "Check your selling prices against what the goods cost."]),
    "too_early": (["Too early for profit suggestions"], [
        "You have {trading_days} of sales so far, for {sales_total} in all.",
        "Turning so few days into \"a month\" would mislead you, so suggestions about profit start on {ready_on}, "
        "after 30 days of sales.",
        "[+payroll_month]Meanwhile, the team's salaries come to {payroll_month} a month: that is what sales need to "
        "cover, with rent and bills.",
        "[+stock_value]The stock in the shop cost {stock_value}."]),
    "salaries_unpaid": (["Salaries not paid in full"], [
        "{unpaid_total} of salaries for finished months isn't recorded as paid, the latest for {unpaid_month}.",
        "Pay it, or record the payment on the Finance page if it was already paid."]),
    "below_cost": (["Stop selling below cost"], [
        ("{under_count} products sold for less than they cost: {under_loss} lost a month.",
         "One product sold for less than it costs: {under_loss} lost a month.",
         "{under_count} products sold for less than they cost: {under_loss_total} lost so far.",
         "One product sold for less than it costs: {under_loss_total} lost so far."),
        "{under_first} costs {under_first_cost} each but sold for {under_first_price} on average."]),
    "raise_price": (["Test a higher price for {product}"], [
        "It brings in {share} of your sales but keeps only {margin} as margin.",
        "A price {step} higher adds about {extra} profit a month if you sell as many, and still pays as long as "
        "its sales fall by less than {drop}."]),
    "discounts": (["Watch your discounts"], [
        "Discounts take {discount_month} a month, {discount_share} of your gross profit.",
        "Every discount comes straight off profit."]),
    "dead_stock": (["Turn stock that doesn't sell into cash"], [
        ("{dead_count} products haven't sold in two months or more, with {dead_value} of cash in them.",
         "{dead_first} hasn't sold in two months or more, with {dead_value} of cash in it."),
        "[+dead_count]The biggest is {dead_first} ({dead_first_value}).",
        "Selling it off, even at cost, frees that cash."]),
    "overstock": (["Buy less of what sells slowly"], [
        "{over_first} has {over_first_days} of sales in stock.",
        ("Across {over_count} products, {over_value} of cash sits in stock beyond two months of sales.",
         "{over_value} of cash sits in it beyond two months of sales.")]),
    "restock": (["Reorder {restock_first} now"], [
        "At its usual pace it runs out in {restock_first_days}, and the supplier takes {restock_lead}.",
        "Order about {restock_first_order} and set its minimum level to {restock_first_point}.",
        "{restock_count} products are at or under their reorder point."]),
    "costs_rising": (["Running costs grow faster than sales"], [
        "Over {trend_months} full months running costs grew {cost_rise_pct} a month, sales {sales_rise_pct}."]),
    "top_cost": (["Look at {top_cost}"], [
        "It costs {top_cost_month} a month, {top_cost_share} of your sales: your biggest running cost."]),
    "payroll": (["Salaries take most of the margin"], [
        "Salaries are {payroll_share} of gross profit ({payroll_now} of {gross_month} a month).",
        "More sales per person, or a better margin, leaves more after paying the team."]),
    "waste": (["Spoiled items cost you money"], [
        "{waste_count} items spoiled in manufacturing, about {waste_month} a month.",
        "Fewer spoiled items is profit without selling more."]),
    "returns_b": (["Find out why {return_product} comes back"], [
        "{return_rate} of it is brought back. Each return costs a sale and the time to handle it."]),
    "breakeven_b": (["Your safety margin"], [
        "You need {breakeven_sales} of sales a month to cover costs and salaries. You sell {sales_month}, so sales "
        "could fall {safety_pct} before you lose money."]),
}
SUMMARIES = (   # the line at the top: the first whose placeholders exist
    "At {pace} a month you reach your goal around {eta}.",
    "You spend {overspend} a month more than you earn.",
    "You save {pace} a month.",
    "These suggestions use {data_days} of history.",
)
SUMMARY_FACTS = ("pace", "eta", "goal_left", "overspend", "data_days", "pace_days", "cushion_months", "savings_rate",
                 "income_month", "spend_month")
BUSINESS_SUMMARIES = (
    "[+ready_on]{trading_days} of sales so far: suggestions about profit start on {ready_on}.",
    "You lose {loss_month} a month: sales of {breakeven_sales} a month would cover your costs.",
    "You make {net_month} net profit a month on {sales_month} of sales.",
    "These suggestions use {data_days} of history.",
)
BUSINESS_SUMMARY_FACTS = ("sales_month", "gross_month", "net_month", "gross_margin", "loss_month", "breakeven_sales",
                          "payroll_now",
                          "data_days", "window_days", "trading_days", "ready_on", "sales_total")

_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_PREFIX = re.compile(r"^(?:cut|trim|price)\d+_")
MAX_TITLE, MAX_TEXT, MAX_SUMMARY = 90, 420, 260


def local_names(action):
    """{name in the sentences: fact name}: cut2_saves → saves."""
    return {_PREFIX.sub("", f): f for f in action.facts}


# ---- numbers as words ------------------------------------------------------------------------------------------

def _unit(n, one, many, tr):
    return tr(one) if n == 1 else tr(many, n=n)


def show(fact, base, lang="en", tr=None):
    """A fact written out: 1,240 CAD · 18% · 4.5 months · March 2027 · 30 days."""
    from app.utils.i18n import month_year

    tr = tr or (lambda text, **v: text.format(**v) if v else text)
    v, kind = fact.value, fact.kind
    if v is None:
        return "—"
    if kind == "money":
        from app.utils.money import decimals
        d = 0 if abs(v) >= 100 else decimals(base)
        sign = "-" if v < 0 and round(abs(v), d) else ""
        return f"{sign}{abs(v):,.{d}f} {base}"
    if kind == "pct":
        return f"{v:.0f}%" if abs(v) >= 10 or v == round(v) else f"{v:.1f}%"
    if kind == "months":
        if v < 1:
            weeks = round(v * 30.44 / 7)
            return tr("less than a week") if weeks < 1 else _unit(weeks, "about 1 week", "about {n} weeks", tr)
        n = round(v, 1) if v < 10 else round(v)
        n = int(n) if n == int(n) else n
        return _unit(n, "1 month", "{n} months", tr)
    if kind == "days":
        return _unit(int(v), "1 day", "{n} days", tr)
    if kind == "date":
        return month_year(v, lang)
    if kind == "day":                                   # a day: January 11, 2027 · 11 janvier 2027
        from app.utils.i18n import MONTHS
        month = MONTHS.get(lang, MONTHS["en"])[v.month - 1]
        return f"{v.day} {month} {v.year}" if lang == "fr" else f"{month} {v.day}, {v.year}"
    if kind == "count":
        return f"{int(v):,}"
    if kind == "text":
        return tr(str(v))
    return str(v)


def fill(text, names, facts, base, lang="en", tr=None, html=False):
    """Put the numbers in. names: {placeholder: fact name}. html=True: each value in <b> and the rest escaped."""
    from markupsafe import Markup, escape

    def one(m):
        value = show(facts[names[m.group(1)]], base, lang, tr)
        return str(Markup("<b>{}</b>").format(value)) if html else value

    if html:
        parts, last = [], 0
        for m in _PLACEHOLDER.finditer(text):
            parts.append(str(escape(text[last:m.start()])))
            parts.append(one(m))
            last = m.end()
        parts.append(str(escape(text[last:])))
        return Markup("".join(parts))
    return _PLACEHOLDER.sub(one, text)


# ---- the built-in words ----------------------------------------------------------------------------------------

_CONDITION = re.compile(r"^\[([+-])(\w+)\]")


def _fits(text, names):
    """All its placeholders exist, and its conditions hold: "[+x]…" only when fact x exists, "[-x]…" only when not."""
    while True:
        m = _CONDITION.match(text)
        if not m:
            break
        if (m.group(1) == "+") != (m.group(2) in names):
            return False
        text = text[m.end():]
    return all(n in names for n in _PLACEHOLDER.findall(text))


def _bare(text):
    """The sentence without its conditions."""
    while _CONDITION.match(text):
        text = text[_CONDITION.match(text).end():]
    return text


def built_in(action, tr=None):
    """{"title", "text"} with placeholders, from TEMPLATES, in the page's language (tr translates)."""
    tr = tr or (lambda t: t)
    names = local_names(action)
    titles, sentences = TEMPLATES.get(action.kind, ([action.kind], []))
    title = next((tr(_bare(t)) for t in titles if _fits(t, names)), tr(_bare(titles[-1])))
    kept = []
    for s in sentences:
        options = s if isinstance(s, tuple) else (s,)
        found = next((o for o in options if _fits(o, names)), None)
        if found:
            kept.append(tr(_bare(found)))
    return {"title": title, "text": " ".join(kept)}


def built_in_summary(facts, tr=None, summaries=SUMMARIES):
    tr = tr or (lambda t: t)
    return next((tr(_bare(s)) for s in summaries if _fits(s, facts)), "")


# ---- checking what the AI wrote --------------------------------------------------------------------------------

def check(text, allowed, longest):
    """True when the text may be used: only allowed placeholders, no digit of its own, no stray braces, not too long."""
    if not isinstance(text, str) or not text.strip() or len(text) > longest:
        return False
    if any(n not in allowed for n in _PLACEHOLDER.findall(text)):
        return False
    rest = _PLACEHOLDER.sub("", text)
    return not re.search(r"[0-9{}<>]", rest)


# ---- asking the AI ---------------------------------------------------------------------------------------------

def request_for_ai(actions, facts, base, lang, kind="personal", summary_facts=SUMMARY_FACTS):
    """What Gemini is sent: each suggestion, what its numbers are and how they read. Nothing else about the person."""
    def described(fact):
        if fact.private:
            return {"is": fact.about, "reads": "(a person's name)"}
        return {"is": fact.about, "reads": show(fact, base, lang)}

    items = []
    for a in actions:
        names = local_names(a)
        items.append({"id": a.id, "kind": a.kind, "level": a.level,
                      "numbers": {n: described(facts[f]) for n, f in names.items()},
                      "example": built_in(a)})
    summary = {n: described(facts[n]) for n in summary_facts if n in facts}
    return {"language": "French" if lang == "fr" else "English", "app": f"CountWell {kind.title()}",
            "summary_numbers": summary, "suggestions": items}


INSTRUCTIONS = """You write the suggestions page of a money app. The app has already worked out every number and
decided every suggestion; you only choose the words. "app" says whose money it is: a person's (CountWell
Personal) or a business's (CountWell Business, talk to its owner or manager).

RULES (any answer that breaks one is thrown away):
- Never write a digit. Every number is a placeholder in curly braces, exactly as given in "numbers": {pace}, {eta}.
  Use only the placeholders listed for that suggestion (for the summary: "summary_numbers").
- Don't describe sizes ("small", "huge") or compare numbers yourself: the numbers may change before they are shown.
- No new advice, no products, no investments, no legal or tax advice. Say only what the suggestion says, warmly and
  plainly, to one person ("you"). A title of at most 8 words, a text of at most 3 short sentences. No markdown.
- Write in {language}.

Answer JSON only: {"summary": "one sentence for the top of the page",
                   "items": [{"id": "the suggestion's id", "title": "…", "text": "…"}]}
"""

SCHEMA = {"type": "OBJECT", "properties": {
    "summary": {"type": "STRING"},
    "items": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "id": {"type": "STRING"}, "title": {"type": "STRING"}, "text": {"type": "STRING"}},
        "required": ["id", "title", "text"]}}},
    "required": ["summary", "items"]}


def ai_words(actions, facts, base, lang, kind="personal", post=None, key=None, models=(), log=None,
             summary_facts=SUMMARY_FACTS):
    """{"summary": …, "items": {id: {"title", "text"}}} from Gemini, only the parts that pass check();
    None when it can't be reached. post(url, body, key) does the HTTP call (flora_ai._post)."""
    from app.flora_ai import ENDPOINT

    ask = request_for_ai(actions, facts, base, lang, kind, summary_facts)
    body = {"systemInstruction": {"parts": [{"text": INSTRUCTIONS.replace("{language}", ask["language"])}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps(ask, ensure_ascii=False)}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 4096,
                                 "responseMimeType": "application/json", "responseSchema": SCHEMA}}
    answer = None
    for model in dict.fromkeys(models):
        try:
            data = post(ENDPOINT.format(model=model), body, key)
            parts = data["candidates"][0]["content"]["parts"]
            answer = json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
            break
        except Exception as e:  # noqa: BLE001 — a missing model, the free limit, a slow or odd answer: next / none
            if log:
                log("AI suggests: no usable answer from %s (%s)", model, type(e).__name__)
            if getattr(e, "code", None) == 404:
                continue
            return None
    if not isinstance(answer, dict):
        return None
    out = {"summary": None, "items": {}}
    summary_allowed = {n for n in summary_facts if n in facts}
    if check(answer.get("summary"), summary_allowed, MAX_SUMMARY):
        out["summary"] = answer["summary"].strip()
    by_id = {a.id: a for a in actions}
    for item in answer.get("items") or []:
        a = by_id.get(item.get("id")) if isinstance(item, dict) else None
        if a is None:
            continue
        allowed = set(local_names(a))
        if check(item.get("title"), allowed, MAX_TITLE) and check(item.get("text"), allowed, MAX_TEXT):
            out["items"][a.id] = {"title": item["title"].strip(), "text": item["text"].strip()}
    return out


def signature(actions, lang):
    """Same suggestions (kinds and the numbers they quote), same words: no need to ask the AI again."""
    import hashlib
    raw = json.dumps([lang] + [[a.id, a.kind, sorted(a.facts)] for a in actions])
    return hashlib.sha256(raw.encode()).hexdigest()[:32]
