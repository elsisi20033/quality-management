"""Shared by the parts of «لاست المنتجات»: what a person sees, and writing a time and a length of time."""
import datetime

from django.db.models import Q
from django.utils import timezone

from ..models import Branch, Stockout, StockoutSettings
from ..page_memo import once
from ..permissions import allowed_branches, can


def settings():
    return once("stockout settings", StockoutSettings.get)


def form_branches(user):
    """The branches this person may report a product in: their working sales branches."""
    return allowed_branches(user, Branch.objects.filter(active=True, type="sales"))


def visible(user):
    """The stockouts of the branches this person sees."""
    if not can(user, "stockout.view") and not can(user, "stockout_bar.view"):
        return Stockout.objects.none()
    return Stockout.objects.filter(branch__in=allowed_branches(user)).select_related("branch")


def open_now(user):
    """What is out now, the longest first."""
    going_on = Q(until=None) | Q(until__gt=timezone.now())   # one whose time just came goes before the clock ends it
    return visible(user).filter(going_on, ended_at=None, branch__active=True).order_by("started_at", "pk")


def clock(value):
    """13:56 → «1:56 PM», 00:30 → «12:30 AM». Takes a time or a moment; "" for none."""
    if value is None:
        return ""
    if isinstance(value, datetime.datetime):
        value = timezone.localtime(value)
    # the space doesn't break, so AM / PM never goes alone to the next line
    return f"{value.hour % 12 or 12}:{value.minute:02d}\u00a0{'AM' if value.hour < 12 else 'PM'}"


def duration(seconds):
    """4980 → «1 س 23 د»; less than a minute → «أقل من دقيقة»."""
    minutes = int(seconds) // 60
    if minutes < 1:
        return "أقل من دقيقة"
    days, rest = divmod(minutes, 24 * 60)
    parts = [(days, "يوم"), (rest // 60, "س"), (rest % 60, "د")]
    return " ".join(f"\u2068{number}\u2069 {unit}" for number, unit in parts if number)
