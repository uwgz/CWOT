"""Business documents: managers and administrators upload; a manager shares only with Everyone, Managers or one
non-administrator, and edits only their own. Administrators do anything (BusinessDocument.can_see)."""
from sqlalchemy.orm import joinedload
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import BusinessDocument, Employee, Role
from app.models.business.document import VISIBILITY
from app.routes.business.notifications.services import LINKS, notify
from app.utils.tenant import for_business

MAX_BYTES = 3_000_000          # per file; one upload can be 4 MB in total (MAX_CONTENT_LENGTH, Vercel allows 4.5 MB)

# Allowed files: extension -> (type to serve, how its content must start). Checked by content, not just the name.
TYPES = {
    "pdf": ("application/pdf", (b"%PDF",)),
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "webp": ("image/webp", (b"RIFF",)),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", (b"PK\x03\x04",)),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (b"PK\x03\x04",)),
    "doc": ("application/msword", (b"\xd0\xcf\x11\xe0",)),
    "xls": ("application/vnd.ms-excel", (b"\xd0\xcf\x11\xe0",)),
    "csv": ("text/csv", ()),
    "txt": ("text/plain", ()),
}
OPENS_IN_BROWSER = {"application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain"}
ACCEPT = ",".join("." + ext for ext in TYPES)


class DocumentError(ValueError):
    """field: which box the message belongs to ('file', 'visibility' or 'employee_id')."""

    def __init__(self, message, field="visibility"):
        super().__init__(message)
        self.field = field


def read_upload(file):
    """Check an uploaded file. Returns (filename, mime, data). Raises DocumentError with a message for people."""
    if file is None or not file.filename:
        raise DocumentError("Choose a file.", "file")
    name = secure_filename(file.filename) or "document"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in TYPES:
        raise DocumentError("Upload a PDF, a picture (PNG, JPG), a Word or Excel file, or a CSV/text file.", "file")
    data = file.read(MAX_BYTES + 1)
    if not data:
        raise DocumentError("That file is empty.", "file")
    if len(data) > MAX_BYTES:
        raise DocumentError(f"That file is too big: at most {MAX_BYTES // 1_000_000} MB.", "file")
    mime, starts = TYPES[ext]
    if starts and not any(data.startswith(s) for s in starts):
        raise DocumentError(f"That file isn't a real .{ext} file.", "file")
    if not starts and b"\x00" in data[:4096]:
        raise DocumentError(f"That file isn't a plain .{ext} file.", "file")
    return name[-255:], mime, data


def visibility_choices(user):
    """[(value, label, hint)] the user may pick."""
    choices = [("all", VISIBILITY["all"], "Everyone in the business"),
               ("manager", VISIBILITY["manager"], "Managers and administrators")]
    if user.has_role(Role.ADMIN):
        choices.append(("admin", VISIBILITY["admin"], "Only administrators"))
    choices.append(("person", "One person", "That person, and everyone with a higher role than theirs"))
    return choices


def employee_choices(user):
    """The employees a 'one person' document can be for (managers can't pick administrators)."""
    people = for_business(Employee, user.business_id).order_by(Employee.first_name, Employee.last_name).all()
    if not user.has_role(Role.ADMIN):
        people = [e for e in people if not (e.user is not None and e.user.role == Role.ADMIN)]
    return people


def _check_visibility(user, visibility, employee_id):
    """(visibility, employee or None), or DocumentError."""
    if visibility not in {v for v, _, _ in visibility_choices(user)}:
        raise DocumentError("Choose who can see this document.")
    if visibility != "person":
        return visibility, None
    employee = None
    if str(employee_id or "").isdigit():
        employee = next((e for e in employee_choices(user) if e.id == int(employee_id)), None)
    if employee is None:
        raise DocumentError("Choose the person this document is for.", "employee_id")
    return visibility, employee


def visible_documents(user):
    """The documents this user may see, newest first."""
    docs = (for_business(BusinessDocument, user.business_id)
            .options(joinedload(BusinessDocument.employee), joinedload(BusinessDocument.uploaded_by))
            .order_by(BusinessDocument.created_at.desc(), BusinessDocument.id.desc()).all())
    return [d for d in docs if d.can_see(user)]


def can_change(user, doc):
    return doc.can_see(user) and (user.has_role(Role.ADMIN)
                                  or (user.has_role(Role.MANAGER) and doc.uploaded_by_id == user.id))


def _tell_person(doc, by):
    """The person a document is for gets a notification (and an email), if they can sign in."""
    if doc.visibility != "person" or doc.employee is None or doc.employee.user is None:
        return
    person = doc.employee.user
    if person.id == by.id:
        return
    notify(doc.business_id, [person], kind="document", key=f"doc:{doc.id}", title=f"A document for you: {doc.title}",
           body=f"{by.full_name} shared it with you.", link=LINKS["documents"],
           email={"subject": f"a document for you — {doc.title}",
                  "intro": f"{by.full_name} shared a document with you in {by.business.name}: {doc.title}. "
                           "Sign in to open it."})


def upload(user, *, title, note, visibility, employee_id, file):
    """Save a new document. Returns it. The caller commits."""
    visibility, employee = _check_visibility(user, visibility, employee_id)
    filename, mime, data = read_upload(file)
    doc = BusinessDocument(business_id=user.business_id, title=(title or filename)[:120], note=note or None,
                           filename=filename, mime=mime, size=len(data), data=data, visibility=visibility,
                           employee_id=employee.id if employee else None, uploaded_by_id=user.id,
                           uploaded_by_name=user.full_name[:160])
    db.session.add(doc)
    db.session.flush()
    _tell_person(doc, user)
    return doc


def update(user, doc, *, title, note, visibility, employee_id):
    """Rename a document or change who can see it. The caller commits."""
    if not can_change(user, doc):
        raise DocumentError("You can't change this document.")
    visibility, employee = _check_visibility(user, visibility, employee_id)
    before = (doc.visibility, doc.employee_id)
    doc.title, doc.note = (title or doc.title)[:120], note or None
    doc.visibility, doc.employee_id = visibility, employee.id if employee else None
    db.session.flush()
    db.session.refresh(doc, ["employee"])
    if (doc.visibility, doc.employee_id) != before:
        _tell_person(doc, user)
    return doc


def delete(user, doc):
    if not can_change(user, doc):
        raise DocumentError("You can't delete this document.")
    db.session.delete(doc)
