"""«اتنفذ فعلاً؟»: on the page of a branch's visit, whoever did the visit (or approves it) marks the corrective actions
of the branch's earlier visits as done or not done, as they saw them in the branch. Only the actions of closed
visits within «فعالية الإجراء» days of «إعدادات الاعتماد» are listed. A «not done» tells the branch manager and the
copies of «إجراء متنفذش». Switched on and off from «إعدادات الاعتماد». The page saves through verify.js, which keeps the
answers on the phone when there is no connection and uploads them later."""
import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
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
                                          superseded="", unanswered=False, updated_at__isnull=False)
          .exclude(review="rejected").exclude(preventive="", dept_reply="")
          .select_related("line", "evaluation", "cause_type", "dept"))
    if e.rtype.by_chain:   # seen by person: only the visits this person may open
        qs = qs.filter(evaluation__in=workflow.scope_for(user, Evaluation.objects.filter(kind=e.kind)))
    rows = [a for a in qs.order_by("-evaluation__date", "line_id")
            if (not a.verify or a.verify_in_id == e.pk) and not (a.dispute == "accepted" and not a.line.problem)]
    return rows[:MOST]


def verify_context(user, e):
    """What the visit's page shows: the actions to check."""
    rows = verify_rows(user, e)
    return {"verify_rows": rows, "verify_left": sum(1 for a in rows if not a.verify)}


@require_POST
def capa_verify(request, pk):
    """Saves «اتنفذ / متنفذش» for the earlier actions listed on visit `pk`. verify.js (and offline.js, uploading what
    was saved with no connection) asks for a JSON answer; the plain form goes back to the visit's page."""
    as_json = request.headers.get("X-Entry-Sync") == "1"
    try:
        e = get_object_or_404(workflow.scope_for(request.user, Evaluation.objects.select_related("branch")), pk=pk)
        rows = verify_rows(request.user, e)
        if not rows:
            raise PermissionDenied
    except (Http404, PermissionDenied):
        if not as_json:
            raise
        # 422, not 403 / 404: the phone would take those for «sign in again» / «try later» and keep it waiting forever
        return JsonResponse({"errors": ["التأكد من الإجراءات دي مابقاش متاح ليك في الزيارة دي."]}, status=422)
    failed = _save_answers(request, e, rows)
    for a in failed:
        _tell_failed(a, e)
    errors = _not_listed(request.POST, rows) if as_json else []
    if errors:
        return JsonResponse({"errors": errors}, status=422)
    if request.POST.get("offline") != "1":   # uploaded later: the phone says so itself
        messages.success(request, "اتحفظ التأكد من تنفيذ الإجراءات." + (f" واتبلّغ مدير الفرع بـ {len(failed)} إجراء "
                                                                         "متنفذش." if failed else ""))
    if as_json:
        return JsonResponse({"id": e.pk, "url": reverse("detail", args=[e.pk])})
    return redirect("detail", pk=e.pk)


def _save_answers(request, e, rows):
    """Saves the answers that were sent and changed; returns the actions newly marked «متنفذش»."""
    failed = []
    now = timezone.now()
    with transaction.atomic():
        for a in rows:
            value = request.POST.get(f"verify_{a.pk}")
            if value not in ("", "done", "not_done"):   # not sent (the phone sends only what changed), or not a choice
                continue
            note = " ".join(request.POST.get(f"verify_note_{a.pk}", "").split())[:300]
            if (value, note) == (a.verify, a.verify_note):
                continue
            if value == "not_done" and a.verify != "not_done":
                failed.append(a)
            a.verify, a.verify_note = value, note
            a.verify_by, a.verify_at, a.verify_in = (request.user, now, e) if value else (None, None, None)
            a.save(update_fields=["verify", "verify_note", "verify_by", "verify_at", "verify_in"])
    return failed


def _not_listed(post, rows):
    """What to tell the person when some answers are for actions no longer on the list (checked in another visit
    while this phone had no connection)."""
    listed = {f"verify_{a.pk}" for a in rows}
    sent = {k for k in post if k.startswith("verify_") and not k.startswith("verify_note_")}
    left = len(sent - listed)
    return [f"{left} إجراء ماتحفظش لأنه مابقاش في القايمة (ممكن يكون اتأكد في زيارة تانية)."] if left else []


def _tell_failed(a, newer):
    old = a.evaluation
    pol = workflow.policy(old.kind)
    note = f" — {a.verify_note}" if a.verify_note else ""
    text = workflow.alert("verify_failed", البند=a.line.item_name[:60], الجديدة=f"\u2066{newer.date:%Y-%m-%d}\u2069",
                          الزيارة=workflow.name(old), الملاحظة=note)
    workflow.tell(old, "verify_failed", text, workflow.url(newer), pol,
                  also=workflow.branch_managers(old.branch, pol))
