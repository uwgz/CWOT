"""Property rules: a property has a type, currency, purchase and current value, location and date, and up to
DOC_MAX_COUNT proof-of-purchase PDFs (checked by their content, not their name)."""
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import PersonalProperty as Property, PersonalPropertyDocument as PropertyDocument
from app.models.personal.property import AssetType
from app.utils.currency import to_base

DOC_MAX_BYTES = 3_000_000      # per PDF; one upload can be 4 MB in total (MAX_CONTENT_LENGTH)
DOC_MAX_COUNT = 10


class PropertyError(ValueError):
    pass


def property_rows(user):
    rows = Property.query.filter_by(user_id=user.id).order_by(Property.id.desc()).all()
    docs = {}
    for d in PropertyDocument.query.filter_by(user_id=user.id).order_by(PropertyDocument.id):
        docs.setdefault(d.property_id, []).append(dict(id=d.id, name=d.filename, size=d.size))
    return [dict(id=p.id, kind=p.kind.value, currency=p.currency, purchase_value=p.purchase_value,
                 current_value=p.current_value, location=p.location,
                 acquired_on=p.acquired_on.isoformat() if p.acquired_on else "",
                 base=to_base(p.current_value, p.currency), docs=docs.get(p.id, [])) for p in rows]


def read_documents(files, existing=0):
    """Check uploaded files and return [{filename, size, data}]. All or nothing: PropertyError on any problem."""
    files = [f for f in files if f and f.filename]
    if existing + len(files) > DOC_MAX_COUNT:
        raise PropertyError(f"A property can have at most {DOC_MAX_COUNT} documents.")
    out = []
    for f in files:
        data = f.read(DOC_MAX_BYTES + 1)
        if len(data) > DOC_MAX_BYTES:
            raise PropertyError(f"“{f.filename}” is larger than {DOC_MAX_BYTES // 1_000_000} MB.")
        if b"%PDF-" not in data[:1024]:  # check the content, not the name or what the browser claims
            raise PropertyError(f"“{f.filename}” is not a PDF.")
        name = secure_filename(f.filename) or "document"
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        out.append(dict(filename=name[:255], size=len(data), data=data))
    return out


def _attach(user, prop, docs):
    for d in docs:
        db.session.add(PropertyDocument(user_id=user.id, property_id=prop.id, **d))


def create_property(user, files, *, kind, currency, purchase_value, current_value, location, acquired_on):
    """Returns how many documents were attached. Commits."""
    try:
        docs = read_documents(files)
    except PropertyError as e:
        raise PropertyError(f"Property not saved. {e}")
    prop = Property(user_id=user.id, kind=AssetType(kind), currency=currency, purchase_value=purchase_value,
                    current_value=current_value, location=location, acquired_on=acquired_on)
    db.session.add(prop)
    db.session.flush()
    _attach(user, prop, docs)
    db.session.commit()
    return len(docs)


def update_property(prop, *, kind, currency, purchase_value, current_value, location, acquired_on):
    prop.kind, prop.currency, prop.location, prop.acquired_on = AssetType(kind), currency, location, acquired_on
    prop.purchase_value, prop.current_value = purchase_value, current_value
    db.session.commit()


def add_documents(user, prop, files):
    """Returns how many were added. Commits."""
    have = PropertyDocument.query.filter_by(property_id=prop.id).count()
    docs = read_documents(files, existing=have)
    if not docs:
        raise PropertyError("Choose at least one PDF.")
    _attach(user, prop, docs)
    db.session.commit()
    return len(docs)


def delete_property(prop):
    db.session.delete(prop)  # not Query.delete(): the ORM cascade is what removes its documents
    db.session.commit()


def delete_document(doc):
    db.session.delete(doc)
    db.session.commit()
