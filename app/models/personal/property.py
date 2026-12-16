"""CountWell Personal: properties (house, land, vehicle …) and their proof-of-purchase PDFs."""
from sqlalchemy.orm import deferred

from app.extensions import db
from app.utils.blobstore import StoredFile
from app.models.types import Cents
from app.models.mixins import ValueEnum, enum_col, utc_naive


class AssetType(ValueEnum):
    VEHICLE = "vehicle"
    HOUSE = "house"
    LAND = "land"
    OTHER = "other"


class PersonalProperty(db.Model):
    __tablename__ = "personal_properties"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    kind = db.Column(enum_col(AssetType), nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    purchase_value = db.Column(Cents(), nullable=False)
    current_value = db.Column(Cents(), nullable=False)
    location = db.Column(db.String(160), nullable=False)
    acquired_on = db.Column(db.Date, nullable=False)

    user = db.relationship("PersonalUser", back_populates="properties")
    documents = db.relationship("PersonalPropertyDocument", back_populates="property", cascade="all, delete-orphan")


class PersonalPropertyDocument(db.Model):
    """A PDF proof of purchase. The bytes are deferred, so listing documents never loads the files."""
    __tablename__ = "personal_property_documents"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    property_id = db.Column(db.Integer, db.ForeignKey("personal_properties.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    data = deferred(db.Column(StoredFile("personal/property", "application/pdf"), nullable=False))   # in Vercel Blob
    uploaded_at = db.Column(db.DateTime, default=utc_naive, nullable=False)

    property = db.relationship("PersonalProperty", back_populates="documents")
