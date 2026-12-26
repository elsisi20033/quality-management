"""Which report is «اللي قبله»: the branch's last report of the same kind before this one, among the reports the person
looking may open. And finding the same item in both."""
from django.db.models import Q

from .. import workflow
from ..models import Evaluation


def report_before(user, branch_id, kind, date, night=False, pk=None):
    """The branch's last report before the one of `date` (`pk`: that report, when it is saved already), with its lines.
    None when there is none, or none that `user` may open."""
    earlier = Q(date__lt=date)
    if night:   # the day visit of the same day came before the night one
        earlier |= Q(date=date, night=False)
    if pk:      # two people visited the branch on the same day: whoever saved first comes first
        earlier |= Q(date=date, night=night, pk__lt=pk)
    reports = Evaluation.objects.filter(earlier, branch_id=branch_id, kind=kind)
    return (workflow.scope_for(user, reports).prefetch_related("lines")
            .order_by("-date", "-night", "-pk").first())


def item_finder(lines):
    """A function that finds an item's line among `lines`: by the item itself, or by its name and section when the item
    was deleted and written again since."""
    by_item = {line.item_id: line for line in lines if line.item_id}
    by_name = {(line.section, line.item_name): line for line in lines}
    return lambda item_id, section, name: by_item.get(item_id) or by_name.get((section, name))
