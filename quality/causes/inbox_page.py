"""«بنود الإدارات»: the corrective-action items sent to a department because of their cause type. The people of the
department see their own department's items (in the branches they see), answer them and close them; whoever may open
«إعدادات الاعتماد» (the quality manager) sees every department's."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import workflow
from ..models import CorrectiveAction, Department
from ..permissions import allowed_branches, can, require, role_of, roles
from .routing import answer, deadline

MOST_ROWS = 300   # the page lists at most this many items (the newest first)


def own_department(user):
    """The id of the department of this person's job, or None."""
    r = roles().get(role_of(user))
    return r.department_id if r else None


def sees_all(user):
    """Whoever may open «إعدادات الاعتماد» sees the items of every department."""
    return can(user, "approval_settings.view")


def _items(user, dept_id, state):
    qs = (CorrectiveAction.objects.filter(dept__isnull=False, evaluation__deleted_at__isnull=True,
                                          evaluation__branch__in=allowed_branches(user))
          .select_related("dept", "cause_type", "line", "evaluation__branch", "dept_by"))
    if dept_id:
        qs = qs.filter(dept_id=dept_id)
    qs = qs.filter(dept_done_at__isnull=state == "open")
    return list(qs.order_by("-dept_at")[:MOST_ROWS])


@require("dept_items.view")
def dept_items(request):
    mine = own_department(request.user)
    every = sees_all(request.user)
    if not mine and not every:
        raise PermissionDenied
    choices = list(Department.objects.filter(active=True)) if every else []
    picked = request.GET.get("dept", "")
    dept_id = int(picked) if every and picked.isdigit() else (None if every else mine)
    state = "done" if request.GET.get("state") == "done" else "open"
    rows = []
    for a in _items(request.user, dept_id, state):
        pol = workflow.policy(a.evaluation.kind)
        rows.append({"a": a, "due": deadline(a, pol) if a.dept_at else None,
                     "can_answer": state == "open" and _may_answer(request.user, a, mine, every)})
    return render(request, "quality/causes/dept_items.html", {
        "rows": rows, "state": state, "choices": choices, "dept_id": dept_id, "every": every,
        "mine": Department.objects.filter(pk=mine).first() if mine else None, "most": MOST_ROWS,
        "now": timezone.now(),
    })


def _may_answer(user, a, mine, every):
    return can(user, "dept_items.edit") and (every or a.dept_id == mine)


@require_POST
@require("dept_items.edit")
def dept_item_answer(request, pk):
    """The department's answer to one item; the item closes for the department."""
    a = get_object_or_404(CorrectiveAction.objects.select_related("dept", "line", "evaluation__branch"),
                          pk=pk, dept__isnull=False, dept_done_at__isnull=True)
    if not allowed_branches(request.user).filter(pk=a.evaluation.branch_id).exists():
        raise PermissionDenied
    if not _may_answer(request.user, a, own_department(request.user), sees_all(request.user)):
        raise PermissionDenied
    reply = request.POST.get("reply", "").strip()[:2000]
    back = request.POST.get("next") or reverse("dept_items")
    if not back.startswith("/"):
        back = reverse("dept_items")
    if not reply:
        messages.error(request, "اكتب ردّ الإدارة: عملتوا إيه علشان المشكلة متتكررش.")
        return redirect(back)
    answer(a, request.user, reply)
    messages.success(request, f"اتقفل «{a.line.item_name[:50]}» واتبلّغ مدير الفرع.")
    return redirect(back)
