"""Journal page: entries with a mood, a calendar (entries and repeating transactions) and search."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import PersonalJournalEntry
from app.models.personal.journal import MOODS
from app.routes.personal.journal import bp
from app.routes.personal.journal import services
from app.routes.personal.journal.forms import EntryForm
from app.routes.personal.journal.services import JournalError
from app.routes.personal.transactions import services as transactions
from app.utils.forms import first_error
from app.utils.permissions import personal_login_required
from app.utils import quotes


def _back():
    return redirect(url_for("personal.journal.index"))


def _own_entry_or_404(entry_id):
    entry = db.session.get(PersonalJournalEntry, entry_id)
    if entry is None or entry.user_id != current_user.id:
        abort(404)
    return entry


def _save(entry, success):
    form = EntryForm()
    try:
        if not form.validate_on_submit():
            raise JournalError(first_error(form))
        services.save_entry(entry, title=form.title.data, body=form.body.data, mood=form.mood.data)
        flash(success, "success")
    except JournalError as e:
        flash(str(e), "error")
    return _back()


@bp.route("")
@personal_login_required
def index():
    q = request.args.get("q", "").strip()
    entries, entry_dates = services.entries_page(current_user, q)
    transactions.run_due_recurring(current_user)   # so the calendar starts from the latest copy
    return render_template("personal/journal/index.html", entries=entries, moods=MOODS, q=q, entry_dates=entry_dates,
                           recurring_dates=transactions.recurring_calendar(current_user), quote=quotes.for_person(current_user.id),
                           my_quotes=quotes.own_list(_owner()), max_own=quotes.MAX_OWN)


@bp.route("", methods=["POST"])
@personal_login_required
def create():
    return _save(PersonalJournalEntry(user_id=current_user.id), "Entry saved.")


@bp.route("/<int:entry_id>/edit", methods=["POST"])
@personal_login_required
def edit(entry_id):
    return _save(_own_entry_or_404(entry_id), "Entry updated.")


@bp.route("/<int:entry_id>/delete", methods=["POST"])
@personal_login_required
def delete(entry_id):
    services.delete_entry(_own_entry_or_404(entry_id))
    flash("Entry deleted.", "success")
    return _back()


# ---------------------------------------------------------------- my favourite quotes (quote of the day)

def _owner():
    return {"personal_user_id": current_user.id}


@bp.route("/quotes", methods=["POST"])
@personal_login_required
def add_quote():
    """Add a favourite quote (from the pop-up on Journal): every other day one of them is your quote of the day."""
    try:
        quotes.add_own(_owner(), request.form.get("text"), request.form.get("author"), current_user.name)
        db.session.commit()
        flash("Quote added. It takes its turn as your quote of the day.", "success")
    except quotes.QuoteError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("personal.journal.index"))


@bp.route("/quotes/<int:qid>/edit", methods=["POST"])
@personal_login_required
def edit_quote(qid):
    q = quotes.own_quote(_owner(), qid) or abort(404)
    try:
        q.text, q.author = quotes.clean(request.form.get("text"), request.form.get("author"))
        db.session.commit()
        flash("Quote saved.", "success")
    except quotes.QuoteError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("personal.journal.index"))


@bp.route("/quotes/<int:qid>/delete", methods=["POST"])
@personal_login_required
def delete_quote(qid):
    q = quotes.own_quote(_owner(), qid) or abort(404)
    db.session.delete(q)
    db.session.commit()
    flash("Quote deleted.", "success")
    return redirect(url_for("personal.journal.index"))
