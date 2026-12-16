"""Business audits: Surveys → Audits (administrators make the jobs and read them) and Audit jobs (auditors, who sign
in with the Auditor role, pick a job and do it)."""
from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("audits", __name__, url_prefix=WORKSPACE_PREFIX + "/surveys/audits")
jobs_bp = Blueprint("audit_jobs", __name__, url_prefix=WORKSPACE_PREFIX + "/audit-jobs")

from app.routes.business.audits import jobs, routes  # noqa: E402,F401
