"""The dashboard's line for the time of day ("Night owl mode, Patrick.")."""
from datetime import datetime, timezone

from app.utils.greeting import LINES, greeting


class _Business:
    timezone = "Africa/Kigali"                  # UTC+2


class _User:
    business = _Business()
    first_name = "Patrick"


class _Person:
    business = None
    name = "Aline Uwase"
    zone = "America/Edmonton"                   # UTC-7 in December


def at(hour, day=23):
    return datetime(2026, 12, day, hour, 0, tzinfo=timezone.utc)


def test_the_part_of_the_day_follows_the_business_time_zone():
    assert greeting(_User(), at(20))["part"] == "night"            # 22:00 in Kigali
    assert greeting(_User(), at(1))["part"] == "late"              # 03:00
    assert greeting(_User(), at(7))["part"] == "morning"           # 09:00
    assert greeting(_User(), at(7))["icon"] == "sun" and greeting(_User(), at(20))["icon"] == "moon"


def test_a_line_stays_the_same_all_day_and_names_the_person():
    morning = greeting(_User(), at(7))
    assert morning == greeting(_User(), datetime(2026, 12, 23, 9, 30, tzinfo=timezone.utc))
    assert morning["line"] in LINES["morning"] and morning["name"] == "Patrick"


def test_a_person_gets_their_own_time_zone_and_first_name():
    hi = greeting(_Person(), at(5, day=24))                         # 22:00 on the 23rd in Edmonton
    assert hi["part"] == "night" and hi["name"] == "Aline"


def test_special_days():
    assert greeting(_User(), at(7, day=28))["line"] == "New week, new numbers."                 # a Monday morning
    assert greeting(_User(), at(13, day=25))["line"] == "Friday. Finish strong."                # a Friday afternoon
    assert greeting(_User(), at(17, day=31))["line"] == "Last day of the month. Time to close the books."
