"""Reading a day typed in an address or a form. A day far from the app's own years is not accepted: a report «from the
year 1» would be worked out month by month over thousands of years and keep the server busy."""
import datetime

from django.utils import timezone

FIRST = datetime.date(2000, 1, 1)     # before any data
AHEAD = datetime.timedelta(days=731)  # two years ahead: plans and deadlines


def day_of(value):
    """The day in `value` («2026-12-01»), or None when it isn't one (or is out of the years above)."""
    try:
        day = datetime.date.fromisoformat(value or "")
    except (TypeError, ValueError):
        return None
    return day if FIRST <= day <= timezone.localdate() + AHEAD else None
