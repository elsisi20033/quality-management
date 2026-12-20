"""A branch that keeps closing visits without a corrective action: once a visit closes that way (`capa_missed`) and
the branch has closed «habit_count» visits so in the last «habit_days» days (both in «إعدادات الاعتماد»), the copies
of «فرع متعود مايردش» are told (operations and the sector manager at first). 0 visits = switched off."""
import datetime

from django.utils import timezone

from .. import workflow


def missed_count(e, pol, today=None):
    """How many visits of this report the branch of `e` closed without a corrective action in the last
    `habit_days` days (counting by the visit's date)."""
    from ..models import Evaluation
    today = today or timezone.localdate()
    since = today - datetime.timedelta(days=pol.habit_days - 1)
    return Evaluation.objects.filter(branch_id=e.branch_id, kind=e.kind, capa_missed=True, date__gte=since,
                                     deleted_at__isnull=True).count()


def check_habit(e, pol=None):
    """Called when visit `e` closed without a corrective action. Returns True when the escalation was sent."""
    pol = pol or workflow.policy(e.kind)
    if not pol.habit_count:
        return False
    n = missed_count(e, pol)
    # told when the count reaches the limit, and again each time it reaches it once more (3, 6, 9 …)
    if n < pol.habit_count or n % pol.habit_count:
        return False
    text = workflow.alert("capa_habit", الفرع=e.branch.name, العدد=n, الأيام=pol.habit_days)
    workflow.tell(e, "capa_habit", text, workflow.url(e), pol)
    return True
