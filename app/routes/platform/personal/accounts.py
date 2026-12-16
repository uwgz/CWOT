"""Platform: CountWell Personal accounts. The platform creates them; the person gets a link to choose a password
(30 days, once)."""
import secrets

from sqlalchemy import func

from app.extensions import db
from app.models import PersonalAccount, PersonalSetting, PersonalTransaction, PersonalUser


class PersonalError(ValueError):
    pass


def currencies():
    from app.utils.currency import RATES
    return list(RATES)


def list_accounts():
    """[{id, name, email, username, currency, accounts, transactions, last_active, switched_off, created_at}] — counts
    only, never amounts."""
    from app.utils.currency import base_of

    accounts = dict(db.session.query(PersonalAccount.user_id, func.count(PersonalAccount.id)).group_by(PersonalAccount.user_id).all())
    txs = dict(db.session.query(PersonalTransaction.user_id, func.count(PersonalTransaction.id))
               .group_by(PersonalTransaction.user_id).all())
    return [{"id": u.id, "name": u.name, "email": u.email, "username": u.username, "currency": base_of(u), "accounts": accounts.get(u.id, 0),
             "transactions": txs.get(u.id, 0), "last_active": u.last_active, "switched_off": u.switched_off,
             "created_at": u.created_at}
            for u in PersonalUser.query.order_by(PersonalUser.name).all()]


def set_password_link(user):
    """A single-use link (PERSONAL_INVITE_DAYS) to /private/reset-password/… to choose a password."""
    from app.routes.personal.auth.services import invite_link
    return invite_link(user)


def create_account(name, email, currency, username=""):
    """New personal account with a "Cash in hand" account. Returns (user, set-password link). Commits.
    username: empty -> made from the email (jean.habimana, else habimana.jean, jn.habimana …, never numbers)."""
    from app.models.personal import username as usernames
    from app.routes.personal.accounts.services import create_default_account
    from app.utils.currency import RATES

    from app.routes.platform.subscriptions import missing_price

    problem = missing_price("personal")                 # every account pays: not before its price is set
    if problem:
        raise PersonalError(problem)
    name, email = " ".join((name or "").split()), (email or "").strip().lower()
    if not name or len(name) > 120:
        raise PersonalError("Enter the person's name.")
    if "@" not in email or len(email) > 255:
        raise PersonalError("Enter a valid email address.")
    if currency not in RATES:
        raise PersonalError("Pick a currency from the list.")
    if PersonalUser.query.filter_by(email=email).first():
        raise PersonalError("That email already has a CountWell Personal account.")
    username = (username or "").strip().lower()
    if username:
        problem = usernames.problem(username)
        if problem:
            raise PersonalError(problem)
        if PersonalUser.query.filter_by(username=username).first():
            from app.models.personal.user import free_username
            raise PersonalError(f"The username {username} is taken. Leave it empty to get a free one, "
                                f"e.g. {free_username(name, email)}.")
    user = PersonalUser(name=name, email=email, username=username or None)   # empty: made from the email
    user.set_password(secrets.token_urlsafe(32))    # nobody knows it: they choose their own with the link
    db.session.add(user)
    db.session.flush()
    db.session.add(PersonalSetting(user_id=user.id, base_currency=currency))
    db.session.flush()
    db.session.refresh(user)
    create_default_account(user)                     # every user starts with "Cash in hand"
    db.session.commit()
    return user, set_password_link(user)


def update_account(user, name, email, username, currency):
    """The platform corrects a person's name, email (they sign in with it), username (their pages' address) or main
    currency. Returns what changed, e.g. ["email", "username"]. Commits."""
    from app.models.personal import username as usernames
    from app.routes.personal.settings.services import SettingsError, set_base_currency
    from app.utils.currency import RATES, base_of

    name, email = " ".join((name or "").split()), (email or "").strip().lower()
    username = (username or "").strip().lower()
    if not name or len(name) > 120:
        raise PersonalError("Enter the person's name.")
    if "@" not in email or len(email) > 255:
        raise PersonalError("Enter a valid email address.")
    if PersonalUser.query.filter(PersonalUser.email == email, PersonalUser.id != user.id).first():
        raise PersonalError("That email already has a CountWell Personal account.")
    if not username:
        raise PersonalError("Enter a username: letters with at least one dot, like marie.uwera.")
    problem = usernames.problem(username)
    if problem:
        raise PersonalError(problem)
    if PersonalUser.query.filter(PersonalUser.username == username, PersonalUser.id != user.id).first():
        raise PersonalError(f"The username {username} is taken.")
    if currency not in RATES:
        raise PersonalError("Pick a currency from the list.")
    changed = [k for k, old, new in (("name", user.name, name), ("email", user.email, email),
                                     ("username", user.username, username)) if old != new]
    user.name, user.email, user.username = name, email, username
    db.session.commit()
    if currency != base_of(user):
        try:
            set_base_currency(user, currency)        # converts their savings goal too, like their own Settings do
        except SettingsError as e:
            raise PersonalError(str(e)) from e
        changed.append("currency")
    return changed


def delete_account(user):
    """Delete the person and all their data for good (through the model cascades). Their subscription payments
    are kept, with their name and email, and can be deleted on their own on the Subscriptions page. Commits."""
    from app.models import PersonalSubscriptionPayment
    from app.models.login_code import LoginCode

    PersonalSubscriptionPayment.query.filter_by(personal_user_id=user.id).update(
        {"personal_user_id": None, "person_name": user.name, "person_email": user.email}, synchronize_session=False)
    LoginCode.query.filter_by(kind="personal", account_id=user.id).delete(synchronize_session=False)
    db.session.delete(user)
    db.session.commit()
