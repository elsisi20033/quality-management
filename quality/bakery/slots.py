"""The orders between two moments, or of one day. An order («Slot») is known from its time alone: its BakeryBatch is made
only when a branch changes it or it closes."""
import datetime

from django.db.models import Q
from django.utils import timezone

from ..models import BakeryBatch, BakeryRound
from .common import settings
from .times import order_label, slot_times


class Slot:
    """One order of one day. `batch` is None while nobody touched it."""

    def __init__(self, bakery_round, day, deliver_at, deadline_at, batch=None):
        self.round, self.day, self.batch = bakery_round, day, batch
        self.deliver_at, self.deadline_at = deliver_at, deadline_at
        if self.closed:   # as the bakery was told, whatever the settings became
            self.deliver_at, self.deadline_at = batch.deliver_at, batch.deadline_at
        its = batch if self.closed else bakery_round
        self.name, self.to_store = its.name, its.to_store

    @property
    def label(self):
        """What people call it: «6 صباحا», «الفينيسيا 12 ظهرا»."""
        return order_label(self.name, self.deliver_at)

    @property
    def closed(self):
        return bool(self.batch and self.batch.closed_at)

    @property
    def fixed(self):
        return bool(self.round and self.round.fixed)

    @property
    def key(self):
        """Its place in the page's address: «r3-2026-12-28»."""
        return f"r{self.round.pk if self.round else 0}-{self.day}"

    def open(self, now):
        """May still be changed. The deadline itself decides, not the round of the clock that closes it a moment later."""
        return not self.closed and now < self.deadline_at


def slot_of(bakery_round, day, batch=None):
    return Slot(bakery_round, day, *slot_times(bakery_round, day, settings().day_start), batch)


def slots_of_days(days):
    """Every order of these days, by delivery time: the working ones, and the closed ones of times deleted or stopped
    since."""
    batches = list(BakeryBatch.objects.filter(day__in=days).select_related("round"))
    found = {(batch.round_id, batch.day): batch for batch in batches}
    slots = [slot_of(r, day, found.pop((r.pk, day), None))
             for r in BakeryRound.objects.filter(active=True).prefetch_related("groups") for day in days]
    slots += [Slot(batch.round, batch.day, batch.deliver_at, batch.deadline_at, batch)
              for batch in batches if batch.closed_at and (batch.round is None or not batch.round.active)]
    return sorted(slots, key=lambda slot: slot.deliver_at)


def days_around(now, hours=0):
    """The working days whose orders may be delivered from `now` to `hours` later."""
    first = timezone.localtime(now).date() - datetime.timedelta(days=1)
    last = timezone.localtime(now + datetime.timedelta(hours=hours)).date()
    return [first + datetime.timedelta(days=n) for n in range((last - first).days + 1)]


def coming(now):
    """The orders not delivered yet, as far ahead as the settings say, or as the order itself says."""
    usual = settings().ahead_hours
    rounds = BakeryRound.objects.filter(active=True).exclude(opens_hours=None)
    hours = max([usual, *rounds.values_list("opens_hours", flat=True)])

    def shows(slot):
        before = slot.round.opens_hours if slot.round and slot.round.opens_hours else usual
        return now < slot.deliver_at <= now + datetime.timedelta(hours=before)
    return [slot for slot in slots_of_days(days_around(now, hours)) if shows(slot)]


def due(now):
    """The orders to close now: past their deadline and not delivered yet, or changed by a branch and left open because
    the app was stopped at the time."""
    left_open = BakeryBatch.objects.filter(Q(round__active=True), closed_at=None).values_list("day", flat=True)
    days = sorted({*days_around(now), *left_open, timezone.localtime(now).date() + datetime.timedelta(days=1)})
    return [slot for slot in slots_of_days(days)
            if not slot.closed and slot.deadline_at <= now and (slot.batch or now < slot.deliver_at)]
