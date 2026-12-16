"""Files go to Vercel Blob (in the tests: the memory store), and the database keeps only a reference."""
from io import BytesIO

from PIL import Image
from sqlalchemy import LargeBinary, literal

from app.extensions import db
from app.models import Business
from app.utils import blobstore


def png():
    out = BytesIO()
    Image.new("RGB", (40, 40), "orange").save(out, "PNG")
    return out.getvalue()


def stored(model, column, pk):
    return db.session.query(blobstore.raw(getattr(model, column))).filter(model.id == pk).scalar()


def test_a_file_is_kept_in_blob_and_read_back(app, make_user):
    user = make_user()
    business = user.business
    data = png()
    business.logo, business.logo_version = data, 1
    db.session.commit()
    raw = stored(Business, "logo", business.id)
    assert blobstore.is_ref(raw) and len(raw) < 200                     # only the address is in the database
    db.session.expire_all()
    assert db.session.get(Business, business.id).logo == data           # the app still gets the bytes


def test_the_logo_is_served(app, client, make_user):
    business = make_user().business
    business.logo, business.logo_version = png(), 1
    db.session.commit()
    res = client.get(f"/media/logo/{business.username}.png?v=1")
    assert res.status_code == 200 and res.data[:8] == b"\x89PNG\r\n\x1a\n"


def test_only_files_in_blob_count(app, make_user):
    """Bytes kept in the database itself (the old way) are not read: the app only sees files in Blob."""
    user = make_user()
    db.session.execute(Business.__table__.update().where(Business.id == user.business_id).values(logo=literal(b"old bytes", LargeBinary)))   # past the Blob code
    db.session.commit()
    db.session.expire_all()
    assert db.session.get(Business, user.business_id).logo is None


def test_without_blob_a_file_is_not_saved(app, client, make_user):
    business = make_user().business
    app.config["FILE_STORE"] = ""
    app.config["BLOB_READ_WRITE_TOKEN"] = app.config["BLOB_STORE_ID"] = ""
    business.logo, business.logo_version = png(), 1
    try:
        db.session.commit()
        saved = True
    except Exception:  # noqa: BLE001 — the upload can't happen, so nothing is written
        db.session.rollback()
        saved = False
    assert not saved and stored(Business, "logo", business.id) is None


def test_cleanup_removes_files_nothing_points_to(app, make_user):
    business = make_user().business
    business.logo, business.logo_version = png(), 1
    db.session.commit()
    first = blobstore.url_of(stored(Business, "logo", business.id))
    business.logo, business.logo_version = png(), 2                     # a new logo: the old file is left over
    db.session.commit()
    second = blobstore.url_of(stored(Business, "logo", business.id))
    assert blobstore.cleanup() >= 1
    assert first not in blobstore._memory and second in blobstore._memory
