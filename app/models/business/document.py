"""Business documents (contracts, licences …), kept in the database. visibility: all | manager | admin | person
(one employee and everyone above their role; without an account they count as Staff). Administrators see all."""
from sqlalchemy.orm import deferred

from app.extensions import db
from app.utils.blobstore import StoredFile
from app.models.mixins import TenantMixin, TimestampMixin
from app.models.business.user import Role

VISIBILITY = {
    "all": "Everyone",
    "manager": "Managers",
    "admin": "Administrators only",
    "person": "One person",
}


class BusinessDocument(TenantMixin, TimestampMixin, db.Model):
    __tablename__ = "business_documents"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    note = db.Column(db.String(300))
    filename = db.Column(db.String(255), nullable=False)
    mime = db.Column(db.String(100), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    data = deferred(db.Column(StoredFile("documents"), nullable=False))  # in Vercel Blob; read only when opened
    visibility = db.Column(db.String(10), nullable=False, default="all", index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="SET NULL"), index=True)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    uploaded_by_name = db.Column(db.String(160))                      # kept if that account is removed

    employee = db.relationship("Employee")
    uploaded_by = db.relationship("User")

    @property
    def visibility_label(self):
        if self.visibility == "person":
            return self.employee.full_name if self.employee else "One person (removed)"
        return VISIBILITY.get(self.visibility, self.visibility)

    @property
    def person_level(self):
        """The role level of the person a 'person' document is for (no sign-in account = Staff)."""
        user = self.employee.user if self.employee is not None else None
        return Role.LEVELS.get(user.role if user else Role.STAFF, Role.LEVELS[Role.STAFF])

    def can_see(self, user):
        if user is None or user.business_id != self.business_id:
            return False
        if user.has_role(Role.ADMIN):
            return True
        if self.visibility == "all":
            return True
        if self.visibility == "manager":
            return user.has_role(Role.MANAGER)
        if self.visibility == "person":
            if self.employee is not None and self.employee.user_id == user.id:
                return True                                           # it's for them
            return Role.LEVELS.get(user.role, 0) > self.person_level  # a higher role than theirs
        return False                                                  # admin (only administrators)

    @property
    def kind(self):
        """'pdf' | 'image' | 'word' | 'excel' | 'text' — for the icon and whether it opens in the browser."""
        ext = self.filename.rsplit(".", 1)[-1].lower() if "." in self.filename else ""
        return {"pdf": "pdf", "png": "image", "jpg": "image", "jpeg": "image", "webp": "image", "doc": "word",
                "docx": "word", "xls": "excel", "xlsx": "excel", "csv": "excel", "txt": "text"}.get(ext, "file")
