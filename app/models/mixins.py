"""Columns shared by many tables."""
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy.orm import declared_attr

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


def utc_naive():
    """Now in UTC without a time zone: what the personal_ tables store (replaces the deprecated datetime.utcnow())."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def as_utc(value):
    """SQLite returns naive datetimes; treat them as UTC so comparisons work everywhere."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc) if value is not None else None     # (PostgreSQL: in the session's zone)


class TimestampMixin:
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class TenantMixin:
    """Every business-owned table carries business_id. Always query through app.utils.tenant.scoped()."""

    @declared_attr
    def business_id(cls):
        return db.Column(
            db.Integer,
            db.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )


class ValueEnum(str, Enum):
    """A choice stored as its plain value ('savings'); prints as the value too, so templates show 'savings'."""

    def __str__(self):
        return self.value

    @classmethod
    def values(cls):
        return [m.value for m in cls]


def enum_col(enum_cls):
    """A column holding a ValueEnum's value as a short string."""
    return db.Enum(enum_cls, values_callable=lambda e: [m.value for m in e],
                   native_enum=False, validate_strings=True, length=20)
