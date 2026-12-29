"""Closing an order at its deadline: its quantities are written down for good and the bakery (or the store) is told what is
needed. Done by the app's clock every minute (reminders.run_soon), and by the bread pages before they show anything."""
from django.db import transaction
from django.utils import timezone

from ..deleted import for_good
from ..models import BakeryBatch, BreadOrder, BreadOrderLine
from .common import bread_branches, settings
from .sheet import sheet
from .slots import due
from .telling import tell_make


def locked_batch(slot):
    """This order's row, made if it isn't there, and locked: a branch saving and the clock closing wait for each other."""
    batch, _ = BakeryBatch.objects.get_or_create(
        round=slot.round, day=slot.day, defaults={"deliver_at": slot.deliver_at, "deadline_at": slot.deadline_at})
    return BakeryBatch.objects.select_for_update().get(pk=batch.pk)


def write_lines(order, cells):
    """Write the quantities of `cells` (sheet.py) in this branch's order."""
    for cell in cells:
        BreadOrderLine.objects.update_or_create(order=order, bread_id=cell["bread"], defaults={
            "bread_name": cell["name"], "unit": cell["unit"], "quantity": cell["quantity"], "standing": cell["standing"]})


def _drop_stopped(batch, found):
    """A branch or a bread stopped after somebody asked for it isn't made: it leaves the order, so the order says what the
    bakery was told."""
    branches = [row["branch"].pk for row in found["rows"]]
    breads = [cell["bread"] for row in found["rows"] for cell in row["cells"]]
    with for_good():
        batch.orders.exclude(branch__in=branches).delete()
        BreadOrderLine.objects.filter(order__batch=batch).exclude(bread__in=breads).delete()


@transaction.atomic
def _close(slot, now):
    """Close one order, once: the second of two closing it at the same moment finds it closed."""
    batch = locked_batch(slot)
    if batch.closed_at:
        return
    slot.batch = batch
    found = sheet([slot], bread_branches())[0]
    _drop_stopped(batch, found)
    for row in found["rows"]:
        if row["any"] or row["order"] or any(cell["standing"] for cell in row["cells"]):
            order = row["order"] or BreadOrder.objects.create(batch=batch, branch=row["branch"])
            write_lines(order, row["cells"])
    batch.deliver_at, batch.deadline_at, batch.closed_at = slot.deliver_at, slot.deadline_at, now
    batch.name, batch.to_store = slot.name, slot.to_store
    batch.save()
    if found["any"] and now < slot.deliver_at:   # nothing to make, or it is too late to: nobody is told
        tell_make(slot, found["totals"])


def close_due(now=None):
    """Close every order whose deadline came."""
    if not settings().enabled:
        return
    now = now or timezone.now()
    for slot in due(now):
        _close(slot, now)
