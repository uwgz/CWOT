"""To-do: daily tasks. Managers give them to their team and administrators to anyone; everyone can also add private
tasks of their own. A task comes once (on a date), every day, or on chosen days of the week. Ticking it done keeps
who and when, with an optional note or photo (app/routes/business/todo)."""
from app.extensions import db
from app.models.mixins import TenantMixin, utcnow
from app.utils.blobstore import StoredFile

REPEATS = ("once", "daily", "days")            # once on its date | every day | on the chosen days (Monday = 0)
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class Task(TenantMixin, db.Model):
    __tablename__ = "tasks"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(16), nullable=False, unique=True)              # in its address; random
    title = db.Column(db.String(120), nullable=False)
    details = db.Column(db.Text)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)   # who does it
    given_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    given_by_name = db.Column(db.String(120), nullable=False, default="")
    private = db.Column(db.Boolean, nullable=False, default=False)            # their own: only they see it
    repeat = db.Column(db.String(8), nullable=False, default="once")
    days = db.Column(db.String(20), nullable=False, default="")                # "0,3" = Monday and Thursday
    due = db.Column(db.Date)                                                   # once: the day it is for
    starts = db.Column(db.Date, nullable=False)                                # it shows from this day
    active = db.Column(db.Boolean, nullable=False, default=True)               # stopped: kept for the history
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", foreign_keys=[user_id])
    done = db.relationship("TaskDone", back_populates="task", cascade="all, delete-orphan", passive_deletes=True)

    @property
    def day_numbers(self):
        return [int(d) for d in self.days.split(",") if d.strip().isdigit()]

    def due_on(self, day):
        """Does this task belong on `day`'s list? (A one-time task: on its date, and after it while not done.)"""
        if not self.active or day < self.starts:
            return False
        if self.repeat == "daily":
            return True
        if self.repeat == "days":
            return day.weekday() in self.day_numbers
        return self.due is not None and day >= self.due


class TaskDone(TenantMixin, db.Model):
    """One tick: the task, the day it was for, who ticked it and when, and an optional note or photo."""

    __tablename__ = "task_done"
    __table_args__ = (db.UniqueConstraint("task_id", "day", name="uq_task_done_day"),)

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    day = db.Column(db.Date, nullable=False, index=True)
    done_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    done_by_name = db.Column(db.String(120), nullable=False, default="")
    late = db.Column(db.Boolean, nullable=False, default=False)               # a one-time task done after its date
    note = db.Column(db.String(500))
    photo_code = db.Column(db.String(16))
    photo = db.deferred(db.Column(StoredFile("tasks", "image/jpeg")))

    task = db.relationship("Task", back_populates="done")
