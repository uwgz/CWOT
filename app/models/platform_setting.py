"""Platform → Settings: values changed on the platform instead of .env (contact, prices, social media); a setting
with no row uses .env (app/utils/platform_settings.py)."""
from app.extensions import db
from app.models.mixins import utcnow


class PlatformSetting(db.Model):
    __tablename__ = "platform_settings"

    key = db.Column(db.String(60), primary_key=True)          # the .env name, e.g. CONTACT_PHONE
    value = db.Column(db.Text, nullable=False, default="")
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)        # (like every other table)
    updated_by = db.Column(db.String(255))                     # the administrator's email
