"""«اتنفذ فعلاً؟»: on the page of a branch's visit, whoever did the visit (or approves it) marks the corrective actions
of the branch's earlier visits as done or not done, as they saw them in the branch. Only the actions of closed
visits within «فعالية الإجراء» days of «إعدادات الاعتماد» are listed. A «not done» tells the branch manager and the
copies of «إجراء متنفذش». Switched on and off from «إعدادات الاعتماد»."""
import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import workflow
from ..models import CorrectiveAction, Evaluation

MOST = 30   # at most this many earlier actions are listed


def may_verify(user, e):
    """Whoever did this visit, or approves it, checks the earlier actions in it."""
    return not e.deleted_at and (e.created_by_id == user.pk or workflow.may_approve(user, e))


def verify_rows(user, e):
    """The earlier corrective actions of the branch to check in visit `e` ([] when this isn't for this person or
    the check is switched off)."""
    pol = workflow.policy(e.kind)
    if not (workflow.active(e.kind) and pol.capa and pol.verify) or not may_verify(user, e):
        return []
    since = e.date - datetime.timedelta(days=pol.effect_days)
    qs = (CorrectiveAction.objects.filter(evaluation__branch_id=e.branch_id, evaluation__kind=e.kind,
                                          evaluation__deleted_at__isnull=True, evaluation__status="closed",
                                          evaluation__date__lt=e.date, evaluation__date__gte=since,
                                          superseded="", updated_at__isnull=False)
          .exclude(review="rejected").exclude(preventive="", dept_reply="")
          .select_related("line", "evaluation", "cause_type", "dept"))
    rows = [a for a in qs.order_by("-evaluation__date", "line_id")
            if (not a.verify or a.verify_in_id == e.pk) and not (a.dispute == "accepted" and not a.line.problem)]
    return rows[:MOST]


def verify_context(user, e):
    """What the visit's page shows: the actions to check."""
    rows = verify_rows(user, e)
    return {"verify_rows": rows, "verify_left": sum(1 for a in rows if not a.verify)}


@require_POST
def capa_verify(request, pk):
    """Saves «اتنفذ / متنفذش» for the earlier actions listed on visit `pk`."""
    e = get_object_or_404(workflow.scope_for(request.user, Evaluation.objects.select_related("branch")), pk=pk)
    rows = verify_rows(request.user, e)
    if not rows:
        raise PermissionDenied
    failed = []
    now = timezone.now()
    with transaction.atomic():
        for a in rows:
            value = request.POST.get(f"verify_{a.pk}", "")
            if value not in ("", "done", "not_done"):
                continue
            note = " ".join(request.POST.get(f"verify_note_{a.pk}", "").split())[:300]
            if (value, note) == (a.verify, a.verify_note):
                continue
            if value == "not_done" and a.verify != "not_done":
                failed.append(a)
            a.verify, a.verify_note = value, note
            a.verify_by, a.verify_at, a.verify_in = (request.user, now, e) if value else (None, None, None)
            a.save(update_fields=["verify", "verify_note", "verify_by", "verify_at", "verify_in"])
    for a in failed:
        _tell_failed(a, e)
    messages.success(request, "اتحفظ التأكد من تنفيذ الإجراءات." + (f" واتبلّغ مدير الفرع بـ {len(failed)} إجراء "
                                                                     "متنفذش." if failed else ""))
    return redirect("detail", pk=e.pk)


def _tell_failed(a, newer):
    old = a.evaluation
    pol = workflow.policy(old.kind)
    note = f" — {a.verify_note}" if a.verify_note else ""
    text = workflow.alert("verify_failed", البند=a.line.item_name[:60], الجديدة=f"\u2066{newer.date:%Y-%m-%d}\u2069",
                          الزيارة=workflow.name(old), الملاحظة=note)
    workflow.tell(old, "verify_failed", text, workflow.url(newer), pol,
                  also=workflow.branch_managers(old.branch, pol))
