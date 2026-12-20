"""The department's page of the items it answers for («بنود الإدارات › بنود مسؤوليتها»): the people of the department
write and send the corrective action; the quality manager accepts or rejects it. Whoever may open «إعدادات الاعتماد»
sees every department's items, the others their own department's (in the branches they see)."""
import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import workflow
from ..causes.inbox_page import own_department, sees_all
from ..models import Department, DeptAction
from ..permissions import allowed_branches, can, require
from .actions import accept, deadline, reject, send

MOST_ROWS = 300   # the page lists at most this many items (the newest first)
STATES = {"open": ("open", "returned"), "sent": ("sent",), "done": ("accepted",)}


def _rows(user, dept_id, state):
    qs = (DeptAction.objects.filter(evaluation__deleted_at__isnull=True, state__in=STATES[state],
                                    evaluation__branch__in=allowed_branches(user))
          .select_related("dept", "line", "evaluation__branch", "sent_by", "reviewed_by"))
    if dept_id:
        qs = qs.filter(dept_id=dept_id)
    return list(qs.order_by("-asked_at")[:MOST_ROWS])


def _may_write(user, a, mine, every):
    return a.waiting_dept and can(user, "dept_items.edit") and (every or a.dept_id == mine)


@require("dept_items.view")
def owned_items(request):
    mine, every = own_department(request.user), sees_all(request.user)
    if not mine and not every:
        raise PermissionDenied
    picked = request.GET.get("dept", "")
    dept_id = int(picked) if every and picked.isdigit() else (None if every else mine)
    state = request.GET.get("state") if request.GET.get("state") in STATES else "open"
    rows = []
    for a in _rows(request.user, dept_id, state):
        pol = workflow.policy(a.evaluation.kind)
        rows.append({"a": a, "due": deadline(a, pol) if a.waiting_dept else None,
                     "can_write": _may_write(request.user, a, mine, every),
                     "can_review": a.state == "sent" and workflow.may_approve(request.user, a.evaluation)})
    return render(request, "quality/owned/items.html", {
        "rows": rows, "state": state, "every": every, "dept_id": dept_id, "most": MOST_ROWS, "now": timezone.now(),
        "choices": list(Department.objects.filter(active=True)) if every else [],
        "mine": Department.objects.filter(pk=mine).first() if mine else None,
    })


def _get(request, pk):
    a = get_object_or_404(DeptAction.objects.select_related("dept", "line", "evaluation__branch"), pk=pk,
                          evaluation__deleted_at__isnull=True)
    if not allowed_branches(request.user).filter(pk=a.evaluation.branch_id).exists():
        raise PermissionDenied
    return a


def _back(request):
    back = request.POST.get("next") or ""
    return back if back.startswith("/") and not back.startswith("//") else reverse("owned_items")


def _date(text):
    try:
        return datetime.date.fromisoformat((text or "").strip())
    except ValueError:
        return None


@require_POST
@require("dept_items.edit")
def owned_item_send(request, pk):
    """The department sends its corrective action for one item."""
    a = _get(request, pk)
    if not _may_write(request.user, a, own_department(request.user), sees_all(request.user)):
        raise PermissionDenied
    data = {f: request.POST.get(f, "").strip()[:2000] for f in ("cause", "immediate", "preventive")}
    data["owner"] = request.POST.get("owner", "").strip()[:150]
    data["due"] = _date(request.POST.get("due"))
    if not all(data[f] for f in DeptAction.FIELDS):
        messages.error(request, "اكتب السبب والإجراء الفوري والإجراء الوقائي الأول.")
        return redirect(_back(request))
    send(a, request.user, data)
    done = "اتقبل" if a.state == "accepted" else "اتبعت لمدير الجودة يراجعه"
    messages.success(request, f"الإجراء بتاع «{a.line.item_name[:50]}» {done}.")
    return redirect(_back(request))


@require_POST
def owned_item_review(request, pk):
    """The quality manager accepts the department's action, or rejects it with a reason."""
    a = _get(request, pk)
    if a.state != "sent" or not workflow.may_approve(request.user, a.evaluation):
        raise PermissionDenied
    if request.POST.get("action") == "reject":
        reason = request.POST.get("reason", "").strip()[:500]
        if not reason:
            messages.error(request, "اكتب سبب الرفض علشان الإدارة تعرف تعدّل إيه.")
            return redirect(_back(request))
        reject(a, request.user, reason)
        messages.success(request, f"اترفض ورجع لـ{a.dept.name}.")
    else:
        accept(a, request.user)
        messages.success(request, f"اتقبل إجراء {a.dept.name}.")
    return redirect(_back(request))
