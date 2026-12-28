"""Reminding a branch that an order is about to close and nobody there did it yet (every minute, quality/clock.py)."""
import datetime

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .. import alerts
from ..models import Notification
from .closing import locked_batch
from .common import bread_branches, settings
from .sheet import sheet
from .slots import days_around, slots_of_days
from .telling import people, quantities
from .times import day_words, left_words, time_words


def _otherwise(cells):
    """What happens if the branch does nothing."""
    usual = quantities(cells)
    return f"هيتبعت بكميات الجدول الثابت ({usual})" if usual else "مش هيوصل للفرع عيش في الأوردر ده"


def _notes(slot, rows, now):
    """A notification for each person of each branch in `rows`."""
    codes, notes = alerts.who("bakery.remind"), []
    for row in rows:
        branch = row["branch"]
        text = alerts.text("bakery.remind", الأوردر=time_words(slot.deliver_at), الفرع=branch.name,
                           اليوم=day_words(slot.day, timezone.localdate(now)), الديدلاين=time_words(slot.deadline_at),
                           الفاضل=left_words((slot.deadline_at - now).total_seconds()), النتيجة=_otherwise(row["cells"]))
        url = f"{reverse('bakery')}?branch={branch.pk}#{slot.key}"
        notes += [Notification(user=user, text=text[:300], url=url, kind="bakery")
                  for user in people(codes, branch)]
    return notes


@transaction.atomic
def _remind(slot, now):
    """Remind the branches that didn't save this order, once. The lock keeps two clocks from reminding twice."""
    slot.batch = locked_batch(slot)
    if slot.closed or slot.batch.reminded_at:
        return
    waiting = [row for row in sheet([slot], bread_branches())[0]["rows"] if row["cells"] and not row["order"]]
    slot.batch.reminded_at = now
    slot.batch.save(update_fields=["reminded_at"])
    Notification.objects.bulk_create(_notes(slot, waiting, now))


def remind_due(now=None):
    """Remind for every order that closes within the minutes in the settings."""
    if not settings().enabled or not alerts.is_on("bakery.remind"):
        return
    now = now or timezone.now()
    until = now + datetime.timedelta(minutes=settings().remind_minutes)
    # an order is delivered within a day of its deadline, so it is in the days up to a day after `until`
    for slot in slots_of_days(days_around(until, hours=24)):
        if slot.open(now) and slot.deadline_at <= until and not (slot.batch and slot.batch.reminded_at):
            _remind(slot, now)
