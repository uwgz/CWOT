"""AI suggests page (CountWell Personal) and its add-on: off until the platform turns it on, the terms first, then
the suggestions. Gemini is only asked when AI_SUGGESTS_SEND allows it, and its words are checked."""
import json
from datetime import date, timedelta

from app.extensions import db
from app.models import PersonalFeaturePayment, PersonalGoal, PersonalTransaction, PersonalUser
from app.models.personal.finance import TransactionType
from app.utils import features
from tests.personal.test_pages import cash, person, signed_in  # noqa: F401  (fixtures)


def turn_on(user):
    features.record_personal("admin@test", user, "ai", months=1, free=True)
    db.session.commit()


def history(user, days=100):
    acct = cash(user)
    today = date.today()
    for d in range(days):
        day = today - timedelta(days=d)
        if d % 30 == 0:
            db.session.add(PersonalTransaction(user_id=user.id, account_id=acct.id, date=day, amount=400000,
                                               type=TransactionType.INCOME, category="Salary", note="pay"))
        db.session.add(PersonalTransaction(user_id=user.id, account_id=acct.id, date=day, amount=-5000,
                                           type=TransactionType.EXPENSE, category="Groceries", note="food"))
        db.session.add(PersonalTransaction(user_id=user.id, account_id=acct.id, date=day, amount=-3000,
                                           type=TransactionType.EXPENSE, category="Food & Dining", note="lunch"))
    db.session.commit()


def test_off_until_the_platform_turns_it_on(client, person, signed_in):
    page = client.get(signed_in("/private/ai")).get_data(as_text=True)
    assert "the first month is free" in page and "Show my suggestions" not in page


def test_the_terms_come_first_then_the_suggestions(client, person, signed_in):
    turn_on(person)
    history(person)
    db.session.add(PersonalGoal(user_id=person.id, amount=50_000_000))
    db.session.commit()
    page = client.get(signed_in("/private/ai")).get_data(as_text=True)
    assert "Show my suggestions" in page
    client.post(signed_in("/private/ai/agree"), data={"agree": "1"})
    assert db.session.get(PersonalUser, person.id).ai_terms_at is not None
    page = client.get(signed_in("/private/ai")).get_data(as_text=True)
    assert "How we worked this out" in page and "Spend less on" in page
    assert "The wording is CountWell One" in page          # AI_SUGGESTS_SEND is empty in tests: built-in words


def test_gemini_is_asked_once_and_its_digits_are_refused(app, client, person, signed_in, monkeypatch):
    import app.flora_ai as flora
    app.config.update(GEMINI_API_KEY="k", AI_SUGGESTS_SEND="paid", AI_SUGGESTS_GEMINI="on")
    turn_on(person)
    history(person)
    db.session.add(PersonalGoal(user_id=person.id, amount=50_000_000))
    db.session.commit()
    client.post(signed_in("/private/ai/agree"), data={"agree": "1"})
    calls = []

    def fake_post(url, body, key):
        calls.append(body)
        ask = json.loads(body["contents"][0]["parts"][0]["text"])
        items = [{"id": s["id"], "title": "Plain words", "text": "Exactly 12 of them." if i == 0 else "Fine words."}
                 for i, s in enumerate(ask["suggestions"])]
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({"summary": "All good.", "items": items})}]}}]}

    monkeypatch.setattr(flora, "_post", fake_post)
    page = client.get(signed_in("/private/ai")).get_data(as_text=True)
    assert "Fine words." in page and "Exactly 12" not in page
    assert "Amina" not in json.dumps(calls[0])
    client.get(signed_in("/private/ai"))
    assert len(calls) == 1                                  # same suggestions: the saved words are used


def test_the_platform_gives_a_free_month_and_records_payments(app, person):
    turn_on(person)
    assert features.personal_has(person, "ai")
    p = PersonalFeaturePayment.query.filter_by(personal_user_id=person.id).one()
    assert p.free and (p.ends_on - p.starts_on).days >= 28
    import pytest
    with pytest.raises(features.FeatureError):
        features.record_personal("admin@test", person, "ai", months=1, free=True)


def test_switched_off_on_the_platform_gemini_is_never_asked(app, client, person, signed_in, monkeypatch):
    import app.flora_ai as flora
    app.config.update(GEMINI_API_KEY="k", AI_SUGGESTS_SEND="paid", AI_SUGGESTS_GEMINI="")
    turn_on(person)
    history(person)
    client.post(signed_in("/private/ai/agree"), data={"agree": "1"})
    monkeypatch.setattr(flora, "_post", lambda *a: (_ for _ in ()).throw(AssertionError("Gemini was asked")))
    page = client.get(signed_in("/private/ai")).get_data(as_text=True)
    assert "The wording is CountWell One" in page
