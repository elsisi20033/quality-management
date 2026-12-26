"""«المرة اللي فاتت» beside each item of a report being filled in: the rating, the note and the photos the item had in the
branch's last report, and the notes written on it before. All of it is only shown: the person rates again, and a problem
needs a photo of today."""
from django.db.models import prefetch_related_objects
from django.utils import timezone

from ..general import current as general
from .ready_notes import ready_notes
from .reports import item_finder, report_before


def beside(user, branch, items, kind, date, night=False, pk=None):
    """For the form of a branch's report of `date` (`pk`: the report, when it is saved already): the last report, and by
    item id its line there and its ready notes. Nothing while the setting is off."""
    if not branch or not items or not general().easy_last_time:
        return {"report": None, "lines": {}, "notes": {}}
    before, lines = report_before(user, branch.pk, kind, date or timezone.localdate(), night, pk), {}
    if before:
        prefetch_related_objects([before], "lines__photos")
        find = item_finder(before.lines.all())
        for item in items:
            if line := find(item.pk, item.section, item.name):
                lines[item.pk] = line
    return {"report": before, "lines": lines, "notes": ready_notes(user, items, lines)}
