"""Quotes of the day: only quotes people add (a business in Notes, a person in Journal). One a day, taking turns so
each comes round before any repeats; no quotes, no quote of the day."""
from app.utils.timezones import local_today


def pick(day, own):
    """The quote for this day from a list of quotes, or None when there are none."""
    return own[day.toordinal() % len(own)] if own else None


def _rows(**owner):
    from app.models import Quote

    query = Quote.query.filter_by(business_id=owner.get("business_id"), personal_user_id=owner.get("personal_user_id"))
    return [q.as_dict() for q in query.order_by(Quote.id).all()]


def for_business(business_id, day=None):
    return pick(day or local_today(), _rows(business_id=business_id))


def for_person(user_id, day=None):
    return pick(day or local_today(), _rows(personal_user_id=user_id))


# ---------------------------------------------------------------- quotes people add themselves

MAX_OWN = 500                 # per business / per person


class QuoteError(Exception):
    pass


def clean(text, author):
    """(text, author) as typed, checked: the quote is needed, the author is optional."""
    from app.models.quote import AUTHOR_MAX, TEXT_MAX

    text = " ".join(str(text or "").split()).strip().strip("“”\"").strip()
    author = " ".join(str(author or "").split()).lstrip("—–- ").strip()
    if not text:
        raise QuoteError("Write the quote.")
    if len(text) > TEXT_MAX:
        raise QuoteError(f"Keep the quote under {TEXT_MAX} characters.")
    if len(author) > AUTHOR_MAX:
        raise QuoteError(f"Keep the author under {AUTHOR_MAX} characters.")
    return text, author or None


def add_own(owner, text, author, by_name=None):
    """A new quote for a business ({"business_id": …}) or a person ({"personal_user_id": …}). Not committed."""
    from app.extensions import db
    from app.models import Quote

    text, author = clean(text, author)
    if Quote.query.filter_by(**owner).count() >= MAX_OWN:
        raise QuoteError(f"You can keep at most {MAX_OWN} quotes. Delete some first.")
    quote = Quote(text=text, author=author, created_by_name=by_name, **owner)
    db.session.add(quote)
    return quote


def own_quote(owner, qid):
    from app.models import Quote

    return Quote.query.filter_by(id=qid, **owner).first()


def own_list(owner):
    from app.models import Quote

    return Quote.query.filter_by(**owner).order_by(Quote.id.desc()).all()
