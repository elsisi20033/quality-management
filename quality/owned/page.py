"""Sending and reviewing the corrective action of an item a department answers for: the people of the department
write and send it; the quality manager accepts or rejects it. The items are listed on «الاعتماد»
(approval/dept_part.py); the old page «بنود الإدارات» sends there."""
import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from .. import workflow
from ..causes.inbox_page import answers_items_of
from ..causes.reach import items_reaching
from ..models import DeptAction
from ..permissions import can, require, role_of
from .actions import accept, reject, send


def _may_write(user, a):
    return a.waiting_dept and can(user, "dept_items.edit") and (
        role_of(user) == "admin" or a.dept_id in answers_items_of(user))


@require("dept_items.view")
def owned_items(request):
    """The old page of these items: they are on «الاعتماد» now (approval/dept_part.py). Old links and alerts land
    on its list, with the same filter."""
    return redirect(approvals_link(request.GET.get("state"), request.GET.get("dept")))


def approvals_link(state=None, dept=None):
    """«الاعتماد», at its list of the departments' items, filtered by state («open», «sent», «done») and department."""
    query = f"?dstate={state}" if state in ("open", "sent", "done") else "?dstate=open"
    if dept and str(dept).isdigit():
        query += f"&dept={dept}"
    return reverse("approvals") + query + "#dept"


def _get(request, pk):
    """The item, locked till the request's save ends: sending and reviewing at the same moment wait for each other."""
    a = get_object_or_404(DeptAction.objects.select_for_update(of=("self",)).select_related("dept", "line", "evaluation__branch"), pk=pk,
                          evaluation__deleted_at__isnull=True)
    if not items_reaching(request.user, DeptAction.objects.filter(pk=a.pk)).exists():
        raise PermissionDenied
    return a


def _back(request):
    back = request.POST.get("next") or ""
    return back if back.startswith("/") and not back.startswith("//") else approvals_link()


def _date(text):
    try:
        return datetime.date.fromisoformat((text or "").strip())
    except ValueError:
        return None


@require_POST
@require("dept_items.edit")
@transaction.atomic
def owned_item_send(request, pk):
    """The department sends its corrective action for one item."""
    a = _get(request, pk)
    if not _may_write(request.user, a):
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
@transaction.atomic
def owned_item_review(request, pk):
    """The quality manager accepts the department's action, or rejects it with a reason."""
    a = _get(request, pk)
    if a.state != "sent" or not workflow.may_review_dept(request.user, a):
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
