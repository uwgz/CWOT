"""Trackers (Goals page; app/utils/tracker_table.py): items × periods with + or − amounts and column totals.

    data = {"columns": [{"id": "c1", "title": "January 2026"}, …],
            "rows":    [{"id": "r1", "label": "Business 1", "cells": {"c1": 500000, "c2": -200000}}, …],
            "sort":    {"by": "c1" | "total" | "", "first": "plus" | "minus" | ""}}

Whole cents in the tracker's currency; addressed by a random code."""
from app.extensions import db
from app.models.mixins import utc_naive
from app.utils.tracker_table import column_total


class PersonalTracker(db.Model):
    __tablename__ = "personal_trackers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    code = db.Column(db.String(12), nullable=False, unique=True, index=True)
    title = db.Column(db.String(80), nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    data = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_naive)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_naive, onupdate=utc_naive)

    user = db.relationship("PersonalUser", back_populates="trackers")

    @property
    def columns(self):
        return (self.data or {}).get("columns") or []

    @property
    def rows(self):
        return (self.data or {}).get("rows") or []

    def column_total(self, cid):
        return column_total(self.data, cid)

