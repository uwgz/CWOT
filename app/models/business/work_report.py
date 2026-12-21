"""Work reports employees send (not administrators).
    WorkReportForm   an administrator's questions, how often they are due, and who fills them
    WorkReport       one person's report for one period ("2026-11-16" or "2026-W47"); answers by question id
    WorkReportFile   a photo or PDF sent with a report
"""
from sqlalchemy.orm import deferred

from app.extensions import db
from app.utils.blobstore import StoredFile
from app.models.mixins import TenantMixin, TimestampMixin, utcnow

FREQUENCIES = {"daily": "Daily", "weekly": "Weekly"}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
REMIND_HOUR = 22                                    # 10 PM in each person's own time zone

form_people = db.Table(
    "work_report_form_people",
    db.Column("form_id", db.Integer, db.ForeignKey("work_report_forms.id", ondelete="CASCADE"), primary_key=True),
    db.Column("user_id", db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)


def period_of(frequency, day):
    """The period a date falls in: '2026-11-16' (daily) or '2026-W47' (weekly, ISO weeks start on Monday)."""
    if frequency == "weekly":
        year, week, _ = day.isocalendar()
        return f"{year}-W{week:02d}"
    return day.isoformat()


def period_label(frequency, period):
    """'2026-W47' -> 'Week of Nov 16, 2026'; '2026-11-16' -> 'Mon, Nov 16, 2026'."""
    from datetime import date

    if frequency == "weekly" and "-W" in period:
        year, week = period.split("-W")
        monday = date.fromisocalendar(int(year), int(week), 1)
        return f"Week of {monday:%b} {monday.day}, {monday.year}"
    day = date.fromisoformat(period)
    return f"{day:%a}, {day:%b} {day.day}, {day.year}"


class WorkReportForm(TenantMixin, TimestampMixin, db.Model):
    __tablename__ = "work_report_forms"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(16), nullable=False, unique=True, index=True)   # in its address: /<biz>/work-reports/<code>
    title = db.Column(db.String(120), nullable=False)
    frequency = db.Column(db.String(10), nullable=False, default="daily")
    days = db.Column(db.JSON, nullable=False, default=list)       # weekdays it is due, 0 = Monday (weekly: one day)
    questions = db.Column(db.JSON, nullable=False, default=list)  # same shape as survey questions
    everyone = db.Column(db.Boolean, nullable=False, default=True)  # everyone except administrators
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # made in steps (pop-ups): the next step to do, "who" or "questions"; None once made (it is then on)
    draft = db.Column(db.String(10))
    created_by_name = db.Column(db.String(160))

    people = db.relationship("User", secondary=form_people, lazy="selectin")
    reports = db.relationship("WorkReport", back_populates="form", cascade="all, delete-orphan", passive_deletes=True)

    @property
    def frequency_label(self):
        return FREQUENCIES.get(self.frequency, self.frequency)

    @property
    def days_label(self):
        days = sorted(self.days or [])
        if self.frequency == "weekly":
            return WEEKDAYS[days[0]] if days else ""
        if days == list(range(7)):
            return "Every day"
        if days == list(range(6)):
            return "Monday to Saturday"
        if days == list(range(5)):
            return "Monday to Friday"
        return ", ".join(WEEKDAYS[d][:3] for d in days)

    def is_due_on(self, day):
        return day.weekday() in (self.days or [])

    def period(self, day):
        return period_of(self.frequency, day)


class WorkReport(TenantMixin, db.Model):
    __tablename__ = "work_reports"
    __table_args__ = (db.UniqueConstraint("form_id", "user_id", "period", name="uq_work_reports_period"),)

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(16), nullable=False, unique=True, index=True)
    form_id = db.Column(db.Integer, db.ForeignKey("work_report_forms.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user_name = db.Column(db.String(160))
    period = db.Column(db.String(10), nullable=False, index=True)
    answers = db.Column(db.JSON, nullable=False, default=dict)
    sent_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime(timezone=True))

    form = db.relationship("WorkReportForm", back_populates="reports")
    user = db.relationship("User")
    files = db.relationship("WorkReportFile", back_populates="report", cascade="all, delete-orphan", passive_deletes=True,
                            order_by="WorkReportFile.id")

    @property
    def period_label(self):
        return period_label(self.form.frequency, self.period)


class WorkReportFile(TenantMixin, db.Model):
    __tablename__ = "work_report_files"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(16), nullable=False, unique=True, index=True)
    report_id = db.Column(db.Integer, db.ForeignKey("work_reports.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    mime = db.Column(db.String(100), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    data = deferred(db.Column(StoredFile("work-reports"), nullable=False))     # in Vercel Blob

    report = db.relationship("WorkReport", back_populates="files")

    @property
    def is_image(self):
        return self.mime.startswith("image/")
