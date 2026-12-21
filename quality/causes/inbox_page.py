"""The department's answer to a corrective-action item sent to it because of its cause type, and who sees which
department's items. The items themselves are listed on «الاعتماد» (approval/dept_part.py); the old page
«بنود الإدارات» sends there. The people of a department answer their own department's items (in the branches they
see); whoever may open «إعدادات الاعتماد» (the quality manager) sees every department's."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..models import CorrectiveAction
from ..permissions import allowed_branches, can, require, role_of, roles


def own_department(user):
    """The id of the department of this person's job, or None."""
    r = roles().get(role_of(user))
    return r.department_id if r else None


def sees_all(user):
    """Whoever may open «إعدادات الاعتماد» sees the items of every department."""
    return can(user, "approval_settings.view")


@require("dept_items.view")
def dept_items(request):
    """The old page of these items: they are on «الاعتماد» now (approval/dept_part.py). Old links and alerts land
    on its list."""
    from ..owned.page import approvals_link
    return redirect(approvals_link("done" if request.GET.get("state") == "done" else "open", request.GET.get("dept")))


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
    back = request.POST.get("next") or reverse("approvals")
    if not back.startswith("/"):
        back = reverse("approvals")
    if not reply:
        messages.error(request, "اكتب ردّ الإدارة: عملتوا إيه علشان المشكلة متتكررش.")
        return redirect(back)
    from .routing import answer   # here: routing → workflow → owned → this file would loop at import time
    answer(a, request.user, reply)
    messages.success(request, f"اتقفل «{a.line.item_name[:50]}» واتبلّغ مدير الفرع.")
    return redirect(back)
