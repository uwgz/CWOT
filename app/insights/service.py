"""AI suggests, in one call (page()): the numbers (worked out on every visit), the words (kept while the
suggestions are the same, else from Gemini when allowed, else built in), then both put together."""
import json
from datetime import datetime

from flask import current_app

from app.extensions import db
from app.insights import wording
from app.insights.personal import analyse
from app.utils.i18n import current as current_lang, translate

SEND_MODES = ("free-testing", "paid")
# The date of the terms in force (templates/site/ai_terms.html, "Last updated"). Agreed before it: asked again.
TERMS_DATE = datetime(2026, 12, 13)


def agreed(user):
    return bool(user.ai_terms_at and user.ai_terms_at >= TERMS_DATE)


def may_send():
    """Gemini may get the worked-out numbers: switched on in Platform → Settings (AI_SUGGESTS_GEMINI, off unless
    switched on), a key, and AI_SUGGESTS_SEND set on the server on purpose."""
    cfg = current_app.config
    return (cfg.get("AI_SUGGESTS_GEMINI") == "on" and bool(cfg.get("GEMINI_API_KEY"))
            and cfg.get("AI_SUGGESTS_SEND") in SEND_MODES)


def has_access(user):
    from app.utils import features
    return features.personal_has(user, "ai")


def _tr(text, **values):
    return translate(text, **values)


def _owner(user):
    return f"p:{user.id}"


def _saved(owner, lang):
    from app.models import InsightText
    return InsightText.query.filter_by(owner=owner, lang=lang).first()


def _save(owner, lang, sig, words):
    from app.models import InsightText
    row = _saved(owner, lang)
    if row is None:
        row = InsightText(owner=owner, lang=lang)
        db.session.add(row)
    row.signature, row.words = sig, json.dumps(words, ensure_ascii=False)
    from app.models.mixins import utc_naive
    row.made_at = utc_naive()
    db.session.commit()
    return row


def _ask_ai(actions, facts, base, lang, owner, kind="personal", summary_facts=wording.SUMMARY_FACTS):
    """Gemini's words, or None (not allowed, over the day's limit, or no usable answer)."""
    from app.flora_ai import MODELS, _post
    from app.utils import ratelimit

    if not may_send():
        return None
    who = ratelimit.hashed("ai_words", owner)
    if ratelimit.peek("ai_words", who=who) >= ratelimit.LIMITS["ai_words"][0]:
        return None
    ratelimit.hit("ai_words", who=who)
    cfg = current_app.config
    models = [m for m in (cfg.get("AI_SUGGESTS_MODEL"), cfg.get("GEMINI_MODEL"), *MODELS) if m]
    return wording.ai_words(actions, facts, base, lang, kind=kind, post=_post, key=cfg["GEMINI_API_KEY"],
                            models=models, log=current_app.logger.warning, summary_facts=summary_facts)


def words_for(owner, actions, facts, base, lang, fresh=False, kind="personal", summary_facts=wording.SUMMARY_FACTS):
    """{"summary", "items", "ai", "made_at"}: saved words when the suggestions haven't changed, else new ones."""
    sig = wording.signature(actions, lang)
    row = _saved(owner, lang)
    if row is not None and row.signature == sig and not fresh:
        saved = json.loads(row.words)
        return {**saved, "made_at": row.made_at}
    got = _ask_ai(actions, facts, base, lang, owner, kind, summary_facts)
    if got is None:
        if row is not None and row.signature == sig:        # "Refresh" past the limit: keep what we had
            return {**json.loads(row.words), "made_at": row.made_at}
        return {"summary": None, "items": {}, "ai": False, "made_at": None}
    words = {"summary": got["summary"], "items": got["items"], "ai": bool(got["items"] or got["summary"])}
    row = _save(owner, lang, sig, words)
    return {**words, "made_at": row.made_at}


def _how(lines, facts, base, lang):
    names = {n: n for n in facts}
    out = []
    for formula, meaning in lines:
        formula = formula if all(n in names for n in wording._PLACEHOLDER.findall(formula)) else \
            wording._PLACEHOLDER.sub("…", formula)
        out.append((wording.fill(_tr(formula), names, facts, base, lang, _tr), _tr(meaning) if meaning else ""))
    return out


def _compose(report, base, lang, words, summaries, tiles_from):
    """Words + numbers: the cards, the summary line and the tiles of the page."""
    facts = report.facts
    cards = []
    for a in report.ordered():
        names = wording.local_names(a)
        mine = words["items"].get(a.id)
        text = mine or wording.built_in(a, _tr)
        cards.append({"id": a.id, "kind": a.kind, "level": a.level, "ai": bool(mine),
                      "title": wording.fill(text["title"], names, facts, base, lang, _tr, html=True),
                      "text": wording.fill(text["text"], names, facts, base, lang, _tr, html=True),
                      "how": _how(a.how, facts, base, lang)})
    summary = words.get("summary") or wording.built_in_summary(facts, _tr, summaries)
    # a tile may name its span: paces measured over different days must not look like they add up
    tiles = []
    for name, label, *span in tiles_from:
        if name in facts:
            days = facts[span[0]].value if span and span[0] in facts else None
            tiles.append({"label": label, "value": wording.show(facts[name], base, lang, _tr),
                          "span": int(days) if days else None})
    return {"cards": cards, "tiles": tiles[:4], "level": report.level, "base": base,
            "summary": wording.fill(summary, {n: n for n in facts}, facts, base, lang, _tr, html=True) if summary else "",
            "data_days": facts["data_days"].value if "data_days" in facts else 0,
            "window_days": facts["window_days"].value if "window_days" in facts else 0,
            "ai_words": bool(words.get("ai")), "made_at": words.get("made_at"), "may_send": may_send()}


def page(user, fresh=False, today=None):
    """Everything the Personal AI suggests page shows."""
    from app.insights.gather import personal_data

    from app.utils.timezones import personal_today

    data = personal_data(user, today or personal_today(user))
    report = analyse(data)
    lang = current_lang()
    words = words_for(_owner(user), report.ordered(), report.facts, data.base, lang, fresh=fresh)
    out = _compose(report, data.base, lang, words, wording.SUMMARIES,
                   (("pace", "Saved a month", "pace_days"), ("cushion_months", "Cash cushion"),
                    ("savings_rate", "Share of income kept", "window_days"),
                    ("income_month", "Income a month", "window_days"),
                    ("spend_month", "Spending a month", "window_days")))
    out["goal"] = data.goal
    return out


# ---- CountWell Business ----------------------------------------------------------------------------------------

def business_has_access(user):
    """The business has the feature, and the person is a manager or an administrator (of this branch)."""
    from app.models import Role
    return bool(user.business.ai_suggests) and user.has_role(Role.MANAGER)


def business_agreed(business):
    company = business.company or business
    return bool(company.ai_terms_at and company.ai_terms_at >= TERMS_DATE)


def business_page(user, fresh=False, today=None):
    """Everything the Business AI suggests page shows, for the signed-in branch."""
    from app.insights.business_analysis import BusinessAnalysis

    analysis = BusinessAnalysis.from_database(user.business, today)
    report = analysis.report()
    currency = analysis.currency
    lang = current_lang()
    words = words_for(f"b:{user.business_id}", report.ordered(), report.facts, currency, lang, fresh=fresh,
                      kind="business", summary_facts=wording.BUSINESS_SUMMARY_FACTS)
    out = _compose(report, currency, lang, words, wording.BUSINESS_SUMMARIES,
                   (("sales_month", "Sales a month"), ("gross_margin", "Gross margin"),
                    ("net_month", "Net profit a month"), ("breakeven_sales", "Break-even sales"),
                    ("trading_days", "Days of sales"), ("sales_total", "Sold so far"),
                    ("stock_value", "Stock, at cost"), ("payroll_month", "Salaries a month")))
    out["restock"] = report.restock
    return out


def business_full(user, today=None):
    """Everything behind the Business AI suggests page, for "View full analysis": the dates, what was read, every
    product and stock line, the costs, the team, month by month, the check against the Finance page, the formulas."""
    from app.insights import business as rules
    from app.insights.business_analysis import BusinessAnalysis
    from app.utils.money import decimals

    a = BusinessAnalysis.from_database(user.business, today)
    cur, places = a.currency, decimals(a.currency)

    def money(v):
        if v is None:
            return "—"
        return f"{v:,.0f} {cur}" if abs(v) >= 100 or not places else f"{v:,.{places}f} {cur}"

    d = a.dates()
    sales, costs, team, waste, profit = a.sales(), a.costs(), a.team(), a.waste(), a.profit()
    margins = a.margins()
    names = {sku: item.name for sku, item in a.items.items()}
    products = []
    for sku, m in sorted(margins.items(), key=lambda kv: -kv[1]["sales"]):
        products.append({"name": names.get(sku, sku), "sku": sku, "sold": m["sold"], "sales": money(m["sales"]),
                         "cost": money(m["cost"]), "gross": money(m["sales"] - m["cost"]),
                         "margin": f"{m['margin']:.1f}%" if m["margin"] is not None else "—",
                         "share": f"{m['sales'] / sales['sales'] * 100:.1f}%" if sales["sales"] > 0 else "—",
                         "discount": money(m["discount"]) if m["discount"] else "—", "returned": m["returned"] or "—",
                         "loss": m["sales"] < m["cost"]})
    stock = []
    for sku, s in sorted(a.stock().items(), key=lambda kv: -(kv[1]["value"] or 0)):
        item = a.items[sku]
        enough = (s["days_in_stock"] or 0) >= rules.MIN_PRODUCT_DAYS and s["sold_in_window"] >= rules.MIN_PRODUCT_SALES
        # the same test as the AI page's dead-stock card (app/insights/business.py), so the two never disagree
        dead = ((s["in_stock"] or 0) > 0 and (s["value"] or 0) > 0
                and (s["last_sale"] is None or (a.today - s["last_sale"]).days >= rules.DEAD_DAYS)
                and (s["since"] is None or (a.today - s["since"]).days >= rules.DEAD_DAYS))
        stock.append({"name": s["name"], "sku": sku, "in_stock": s["in_stock"], "minimum": item.minimum,
                      "value": money(s["value"]), "since": s["since"], "days_in_stock": s["days_in_stock"] or "—",
                      "sold": s["sold_in_window"], "per_day": f"{s['sold_per_day']:.2f}",
                      "days_left": f"{s['days_left']:.0f}" if s["days_left"] else "—", "last_sale": s["last_sale"],
                      "lead": item.lead_days if item.lead_days is not None else "7 (not set)", "enough": enough,
                      "dead": dead})
    months = [{"month": m["month"], "sales": money(m["pnl"].sales), "cogs": money(m["pnl"].cogs),
               "gross": money(m["pnl"].gross), "running": money(m["pnl"].running),
               "salaries": money(m["pnl"].salaries), "net": money(m["pnl"].net), "negative": m["pnl"].net < 0}
              for m in a.months()]
    per_month = profit["per_month"]
    gross_total = profit["gross"]
    report = a.report()
    facts = report.facts
    return {
        "currency": cur, "dates": d, "level": report.level,
        "inputs": [("Orders", len(a.orders)), ("Returns", len(a.returns)), ("Known customers", a.customer_count),
                   ("Products", len(a.items)), ("Stock movements", len(a.movements)),
                   ("Spoiled runs", len(a.spoiled_runs)), ("Money entries", len(a.money)),
                   ("Team", len(a.employees)), ("Salary payments", len(a.salaries_paid))],
        "sales": [("Sales after returns", money(sales["sales"])), ("Orders", sales["orders"]),
                  ("Refunds", money(sales["refunds"])), ("Average order", money(sales["average_order"])),
                  ("Customers named on orders", sales["customers_named"]),
                  ("Customers on the Customers page", sales["customers_on_partners_page"]),
                  ("Returning customers", sales["returning_customers"])],
        "window": [("Sales", money(sales["sales"])), ("Cost of goods sold", money(profit["cogs"])),
                   ("Gross profit", money(gross_total)),
                   ("Gross margin", f"{gross_total / sales['sales'] * 100:.1f}%" if sales["sales"] > 0 else "—"),
                   ("Running costs", money(profit["running"])), ("Other income", money(profit["other_income"])),
                   ("Salaries paid", money(profit["salaries_paid"]))],
        "per_month": [("Sales", money(per_month["sales"])), ("Gross profit", money(per_month["gross"])),
                      ("Running costs", money(per_month["running"])),
                      ("Salaries (for the days each person was employed)", money(per_month["salaries"])),
                      ("Net", money(per_month["net"]))],
        "net_negative": per_month["net"] < 0,
        "ahead": [(label, money(facts[k].value)) for k, label in
                  (("payroll_now", "Salaries a month from now"), ("breakeven_sales", "Break-even sales a month"),
                   ("sales_gap", "More sales needed a month")) if k in facts],
        "products": products, "stock": stock, "months": months,
        "running": [(c, money(v)) for c, v in sorted(costs["running"].items(), key=lambda kv: -kv[1])],
        "team": {"employees": team["employees"], "payroll": money(team["payroll_month"]),
                 "owed_window": money(team["owed_in_window"]),
                 "periods": [(p, money(o), money(pd), money(max(o - pd, 0))) for p, o, pd in team["periods"]]},
        "waste": {"spoiled": waste["spoiled"], "cost": money(waste["cost"])},
        "check": [(what, money(mine), money(theirs), same)
                  for what, mine, theirs, same in a.check_against_finance(user.business_id)],
        "rules": {"min_days": rules.MIN_TRADING_DAYS, "product_days": rules.MIN_PRODUCT_DAYS,
                  "product_sales": rules.MIN_PRODUCT_SALES, "window": rules.WINDOW_DAYS,
                  "dead_days": rules.DEAD_DAYS},
    }


# ---- the full analysis's address (/<business>/ai/<code>) -------------------------------------------------------

def analysis_code():
    """A new random code for the full analysis page's address, each time: 10 letters like an audit document's. It is
    not saved and protects nothing — the page needs a manager or administrator of the branch — it only names the visit."""
    from app.models.business.survey import new_token
    return new_token()


def is_analysis_code(code):
    from app.models.business.survey import TOKEN_LENGTH, TOKEN_LETTERS
    return len(code or "") == TOKEN_LENGTH and all(c in TOKEN_LETTERS for c in code)
