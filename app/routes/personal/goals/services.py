"""Goal rules: one active savings goal at a time, measured against net worth or account balances only."""


from app.extensions import db
from app.models import PersonalGoal as Goal
from app.routes.personal.notifications import services as notify
from app.utils.currency import base_of
from app.utils.timezones import personal_today


class GoalError(ValueError):
    pass


def active_goal(user):
    return Goal.query.filter_by(user_id=user.id, completed_on=None).order_by(Goal.id.desc()).first()


def goal_history(user):
    return (Goal.query.filter(Goal.user_id == user.id, Goal.completed_on.isnot(None))
            .order_by(Goal.completed_on.desc(), Goal.id.desc()).all())


def set_goal(user, amount, target_date):
    """The active goal: an amount and the date to reach it by (1 month to 30 years away: goal_plan)."""
    from app.utils.goal_plan import deadline_error

    problem = deadline_error(personal_today(user), target_date)
    if problem:
        raise GoalError(problem)
    g = active_goal(user)
    if g:
        g.amount, g.target_date = amount, target_date
    else:
        db.session.add(Goal(user_id=user.id, amount=amount, target_date=target_date))
    db.session.commit()


def set_goal_mode(user, cash_only):
    """Switch the active goal between net worth (False) and account balances only (True)."""
    g = active_goal(user)
    if not g:
        raise GoalError("You have no active goal.")
    g.cash_only = bool(cash_only)
    db.session.commit()


def complete_goal(user):
    from app.routes.personal.dashboard.services import summary

    g = active_goal(user)
    if not g:
        raise GoalError("You have no active goal.")
    if summary(user)["progress"] < g.amount:
        raise GoalError("You have not reached this goal yet.")
    g.completed_on = personal_today()
    notify.add(user, "goal", "Goal completed",
               f"You reached {g.amount:,.0f} {base_of(user)}. Set your next goal when you are ready.",
               level="success", endpoint="personal.goals.index", commit=False)
    db.session.commit()


def delete_goal(user, gid):
    """Delete a completed goal. The active goal is never removed here."""
    g = Goal.query.filter(Goal.id == gid, Goal.user_id == user.id, Goal.completed_on.isnot(None)).first()
    if not g:
        raise GoalError("Goal not found.")
    db.session.delete(g)
    db.session.commit()
