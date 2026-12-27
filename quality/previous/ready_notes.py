"""The ready notes under an item of a report being filled in: what was written on the same problem before, so one tap
writes it (tips.js). Only from the reports this person may open; the most used first, then the newest."""
import datetime

from django.db.models import Count, Max
from django.utils import timezone

from .. import workflow
from ..general import current as general
from ..models import Evaluation, EvaluationLine

LONGEST = 100   # letters: a longer note tells what happened on one day, it isn't a ready one


def ready_notes(user, items, last):
    """{item id: [notes]}, at most as many as the settings say. `last`: the items' lines in the last report; their notes
    have a button of their own («زي المرة اللي فاتت»), so they aren't repeated here."""
    s = general()
    if not s.note_tips:
        return {}
    since = timezone.localdate() - datetime.timedelta(days=s.note_tips_days)
    reports = workflow.scope_for(user, Evaluation.objects.filter(date__gte=since))
    written = (EvaluationLine.objects.filter(item__in=items, problem=True, evaluation__in=reports).exclude(note="")
               .values_list("item_id", "note").annotate(times=Count("pk"), newest=Max("evaluation__date")))
    found = {}   # (item id, the note in small letters) -> [times, newest, the note]
    for item_id, note, times, newest in written:
        text = " ".join(note.split())
        if not 3 <= len(text) <= LONGEST or (item_id in last and _same(text, last[item_id].note)):
            continue
        seen = found.setdefault((item_id, text.casefold()), [0, newest, text])
        seen[0] += times
        seen[1] = max(seen[1], newest)
    out = {}
    for (item_id, _), (_times, _newest, text) in sorted(found.items(), key=lambda f: f[1][:2], reverse=True):
        notes = out.setdefault(item_id, [])
        if len(notes) < s.note_tips:
            notes.append(text)
    return out


def _same(text, note):
    return text.casefold() == " ".join(note.split()).casefold()
