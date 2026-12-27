"""Until when a product is out: until somebody says it is back, until the branch closes, or for a length of time. With a
time to end at, it is available again by itself then."""
import datetime

from django.db import transaction
from django.utils import timezone

from ..models import Stockout
from .common import settings
from .telling import tell_ended

# (what the form sends, its name). The first one is chosen when nothing is
OPEN, DAY, SPAN = "open", "day", "span"
CHOICES = [(OPEN, "لحد ما يتوفر"), (DAY, "لآخر اليوم"), (SPAN, "لمدة محددة")]


def closing_after(branch, now):
    """The next time this branch closes, or None when it works 24 hours."""
    if branch.closes_at is None:
        return None
    today = timezone.localtime(now).date()
    for day in (today, today + datetime.timedelta(days=1)):
        closing = timezone.make_aware(datetime.datetime.combine(day, branch.closes_at))
        if closing > now:
            return closing


def end_time(choice, minutes, branch, now):
    """(when it is available again by itself or None, what is wrong or "")."""
    if choice == DAY:
        closing = closing_after(branch, now)
        return closing, "" if closing else f"{branch.name} شغال 24 ساعة، فمفيش آخر يوم. اختار مدة أو «لحد ما يتوفر»."
    if choice == SPAN:
        if not (minutes.isdecimal() and int(minutes) in settings().span_minutes):
            return None, "اختار المدة."
        return now + datetime.timedelta(minutes=int(minutes)), ""
    return None, ""


@transaction.atomic
def _end(pk, now):
    """End one, once: another round, or somebody pressing «اتوفر» at the same moment, finds it ended."""
    out = (Stockout.objects.select_for_update(of=("self",)).select_related("branch")
           .filter(pk=pk, ended_at=None, until__lte=now).first())
    if out:
        out.ended_at = max(out.until, out.started_at)
        out.save(update_fields=["ended_at"])
    return out


def end_due(now=None):
    """End what reached its time, and tell the call centre. Done by the app's clock every minute (reminders.run_soon),
    and before anybody reports or reads the page."""
    now = now or timezone.now()
    for pk in list(Stockout.objects.filter(ended_at=None, until__lte=now).values_list("pk", flat=True)):
        out = _end(pk, now)
        if out:
            tell_ended(out)
