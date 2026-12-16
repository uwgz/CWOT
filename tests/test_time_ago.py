"""time_ago: "Yesterday" only for the day before, by the date (app/utils/ui.py)."""
from datetime import datetime, timezone

from app.utils.ui import time_ago

NOW = datetime(2026, 12, 14, 14, 6, tzinfo=timezone.utc)          # a Monday afternoon


def test_minutes_and_hours():
    assert time_ago(datetime(2026, 12, 14, 14, 5, 30, tzinfo=timezone.utc), NOW) == "just now"
    assert time_ago(datetime(2026, 12, 14, 13, 20, tzinfo=timezone.utc), NOW) == "46 min ago"
    assert time_ago(datetime(2026, 12, 14, 12, 4, tzinfo=timezone.utc), NOW) == "2 h ago"


def test_yesterday_is_the_day_before_by_the_date():
    assert time_ago(datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc), NOW) == "Yesterday"
    # Saturday evening, 44 hours before Monday afternoon: its date, not "Yesterday"
    assert time_ago(datetime(2026, 12, 12, 18, 2, tzinfo=timezone.utc), NOW) == "Dec 12"
