"""AI suggests: the words. The AI may only quote numbers by name; anything else it writes is thrown away."""
from datetime import date, timedelta

from app.insights import wording
from app.insights.personal import Goal, PersonalData, Txn, analyse

TODAY = date(2026, 12, 13)


def report():
    txns = []
    for d in range(120):
        day = TODAY - timedelta(days=d)
        if d % 30 == 0:
            txns.append(Txn(day, 4000, "Salary"))
        txns += [Txn(day, -50, "Groceries"), Txn(day, -20, "Food & Dining")]
    return analyse(PersonalData(TODAY, "CAD", txns, liquid=2000, goal=Goal(50000, 20000)))


def test_the_check_refuses_digits_unknown_placeholders_and_markup():
    allowed = {"pace", "eta"}
    assert wording.check("At {pace} a month you get there around {eta}.", allowed, 200)
    assert not wording.check("At {pace} a month, about 3 years.", allowed, 200)       # a number of its own
    assert not wording.check("You save {income} a month.", allowed, 200)              # not one of its numbers
    assert not wording.check("<b>{pace}</b>", allowed, 200)
    assert not wording.check("{pace", allowed, 200)
    assert not wording.check("", allowed, 200)
    assert not wording.check("x" * 201, allowed, 200)


def test_every_suggestion_has_built_in_words_that_fill_completely():
    r = report()
    for a in r.actions:
        words = wording.built_in(a)
        names = wording.local_names(a)
        for text in (words["title"], words["text"]):
            filled = wording.fill(text, names, r.facts, "CAD")
            assert "{" not in filled and "}" not in filled, (a.kind, filled)
        assert words["title"], a.kind


def test_numbers_are_written_out_from_the_facts():
    r = report()
    goal_eta = next(a for a in r.actions if a.kind == "goal_eta")
    text = wording.fill("{pace} until {eta}", wording.local_names(goal_eta), r.facts, "CAD")
    pace = r.facts["pace"].value
    assert text.startswith(f"{pace:,.0f} CAD until ")
    assert str(r.facts["eta"].value.year) in text


def test_html_fill_escapes_the_words_and_bolds_the_numbers():
    r = report()
    a = next(a for a in r.actions if a.kind == "goal_eta")
    html = str(wording.fill("Tom & Jerry: {pace}", wording.local_names(a), r.facts, "CAD", html=True))
    assert html.startswith("Tom &amp; Jerry: <b>") and html.endswith(" CAD</b>")


def test_ai_answers_are_used_only_where_they_pass():
    r = report()
    actions = r.ordered()
    first = next(a for a in actions if a.kind == "goal_eta")
    second = next(a for a in actions if a.kind == "goal_cut")
    fake = {"summary": "You are 2 years away.",                                         # a digit: built-in instead
            "items": [{"id": first.id, "title": "Your date", "text": "Around {eta}, at {pace} a month."},
                      {"id": second.id, "title": "Spend less", "text": "That saves 500 a month."},   # a digit
                      {"id": "made-up", "title": "x", "text": "y"}]}
    sent = {}

    def post(url, body, key):
        sent["body"] = body
        import json
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(fake)}]}}]}

    out = wording.ai_words(actions, r.facts, "CAD", "en", post=post, key="k", models=("m",))
    assert out["summary"] is None
    assert out["items"][first.id] == {"title": "Your date", "text": "Around {eta}, at {pace} a month."}
    assert second.id not in out["items"]
    assert "made-up" not in out["items"]
    # what was sent: the suggestions and their numbers, and the rule against digits
    assert "Never write a digit" in sent["body"]["systemInstruction"]["parts"][0]["text"]


def test_names_never_go_to_the_ai():
    from app.insights.personal import Loan
    data = PersonalData(TODAY, "CAD", [Txn(TODAY - timedelta(days=d), -10, "Groceries") for d in range(40)],
                        loans=[Loan("Aline Uwase", True, 300, 5, TODAY - timedelta(days=200), TODAY - timedelta(days=3))])
    r = analyse(data)
    import json
    ask = json.dumps(wording.request_for_ai(r.ordered(), r.facts, "CAD", "en"))
    assert any(a.kind == "loan_overdue" for a in r.actions)
    assert "Aline" not in ask and "(a person's name)" in ask


def test_no_answer_means_none():
    def post(url, body, key):
        raise TimeoutError
    assert wording.ai_words(report().ordered(), report().facts, "CAD", "en", post=post, key="k", models=("m",)) is None
