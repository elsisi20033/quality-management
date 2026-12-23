"""A problem that keeps coming back: the same item of the same branch is a problem again after corrective actions were
sent for it. After «root_after» of them («إعدادات الاعتماد») the branch must write the root cause, and a preventive
action different from every earlier one."""
import datetime

from django.db.models import Q


def past_actions(e, item_id, pol):
    """The corrective actions sent for this item in the branch's earlier reports, newest first, going back as long as
    the problem counts as having come back («effect_days»). Ones that were never sent don't count."""
    from ..models import CorrectiveAction
    if not item_id:
        return []
    # reports from before the items were sent one by one only say when the whole action was sent
    sent = Q(sent_at__isnull=False) | Q(evaluation__capa_submitted_at__isnull=False)
    since = e.date - datetime.timedelta(days=pol.effect_days)
    return list(CorrectiveAction.objects.filter(
        sent, evaluation__branch_id=e.branch_id, evaluation__kind=e.kind, evaluation__deleted_at__isnull=True,
        evaluation__date__lt=e.date, evaluation__date__gte=since, line__item_id=item_id)
        .exclude(preventive="").exclude(unanswered=True).exclude(evaluation__capa_missed=True)
        .select_related("evaluation").order_by("-evaluation__date", "-pk"))


def failed_actions(e, a, pol):
    """The earlier actions of item `a` when there are enough of them to ask for the root cause; else []."""
    if not pol.root_after:
        return []
    past = past_actions(e, a.line.item_id, pol)
    return past if len(past) >= pol.root_after else []
