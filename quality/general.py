"""Reading «الإعدادات العامة» (GeneralSettings) from anywhere in the app, and the rules built on them: the grade of
a percentage, the colours of «في وقتها» and of a supplier's rejection rate, and the night-visit hours. The page that changes them is general_page.py.

The row is kept in memory: read again at the start of each request, every few seconds in background work, and at
once after a save, so a change works without a restart."""
import time

from django.core.signals import request_started
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import GeneralSettings

_cache = {"at": 0.0, "s": None}


def current():
    """The settings row (default values until someone saves the page)."""
    if _cache["s"] is None or time.monotonic() - _cache["at"] > 5:
        _cache["s"], _cache["at"] = GeneralSettings.get(), time.monotonic()
    return _cache["s"]


def forget(**kwargs):
    _cache["s"] = None


request_started.connect(forget, dispatch_uid="general_settings_forget")


@receiver(post_save, sender=GeneralSettings)
@receiver(post_delete, sender=GeneralSettings)
def _saved(**kwargs):
    forget()


def grade(pct):
    """good / mid / bad of a percentage (None for no percentage), by «ممتاز من» and «مقبول من»."""
    if pct is None:
        return None
    s = current()
    return "good" if pct >= s.grade_good else "mid" if pct >= s.grade_mid else "bad"


def ontime_grade(pct):
    """good / mid / bad of a share of corrective actions sent in time (None for no percentage)."""
    if pct is None:
        return None
    s = current()
    return "good" if pct >= s.ontime_good else "mid" if pct >= s.ontime_mid else "bad"


def reject_grade(pct):
    """good / mid / bad of a supplier's rejection rate: here the lower the better."""
    s = current()
    return "good" if pct <= s.reject_good else "mid" if pct <= s.reject_mid else "bad"


GRADE_WORDS = {"good": "جيد", "mid": "متوسط", "bad": "ضعيف"}


def is_night(hour):
    """Whether this hour (0..23) is in the night-visit hours (they may go past midnight: 20 → 3)."""
    s = current()
    if s.night_from <= s.night_to:
        return s.night_from <= hour < s.night_to
    return hour >= s.night_from or hour < s.night_to
