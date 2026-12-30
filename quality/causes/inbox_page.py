"""The department's answer to a corrective-action item sent to it because of its cause type, and who sees which
department's items. The items themselves are listed on «الاعتماد» (approval/dept_part.py); the old page
«بنود الإدارات» sends there. The people of a department answer their own department's items (of the branches
in reach.py) and see those of the departments under it. A job may also answer another department's items, chosen on
the job's page (Role.also_answers): only its items, not its claims. Whoever may open «إعدادات الاعتماد» (the quality manager) sees every department's."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..models import CorrectiveAction, Department
from ..permissions import also_answers, can, own_jobs, require, role_of, roles
from .reach import items_reaching


def own_department(user):
    """The id of the department of this person's job, or None."""
    r = roles().get(role_of(user))
    return r.department_id if r else None


def seen_departments(user):
    """The ids of the departments whose items this person sees: their own and the ones under it."""
    own = own_department(user)
    return {own, *Department.objects.filter(parent_id=own).values_list("pk", flat=True)} if own else set()


def answers_for(user):
    """The ids of the departments whose items this person answers: their own, and the ones under it that have no jobs
    yet (nobody else would answer them)."""
    own = own_department(user)
    return {pk for pk in seen_departments(user) if pk == own or not own_jobs(pk)}


def sees_items_of(user):
    """`seen_departments`, and the other departments whose items this person's job answers too."""
    return seen_departments(user) | also_answers(role_of(user))


def answers_items_of(user):
    """`answers_for`, and the other departments whose items this person's job answers too."""
    return answers_for(user) | also_answers(role_of(user))


def sees_all(user):
    """Whoever may open «إعدادات الاعتماد» sees the items of every department."""
    return can(user, "approval_settings.view")


@require("dept_items.view")
def dept_items(request):
    """The old page of these items: they are on «الاعتماد» now (approval/dept_part.py). Old links and alerts land
    on its list."""
    from ..owned.page import approvals_link
    return redirect(approvals_link("done" if request.GET.get("state") == "done" else "open", request.GET.get("dept")))


def _may_answer(user, a):
    return can(user, "dept_items.edit") and (role_of(user) == "admin" or a.dept_id in answers_items_of(user))


@require_POST
@require("dept_items.edit")
def dept_item_answer(request, pk):
    """The department's answer to one item; the item closes for the department."""
    a = get_object_or_404(CorrectiveAction.objects.select_related("dept", "line", "evaluation__branch"),
                          pk=pk, dept__isnull=False, dept_done_at__isnull=True, evaluation__deleted_at__isnull=True)
    if not items_reaching(request.user, CorrectiveAction.objects.filter(pk=a.pk)).exists():
        raise PermissionDenied
    if not _may_answer(request.user, a):
        raise PermissionDenied
    reply = request.POST.get("reply", "").strip()[:2000]
    back = request.POST.get("next") or reverse("approvals")
    if not back.startswith("/"):
        back = reverse("approvals")
    if not reply:
        messages.error(request, "اكتب ردّ الإدارة: عملتوا إيه علشان المشكلة متتكررش.")
        return redirect(back)
    from .routing import answer   # here: routing → workflow → owned → this file would loop at import time
    if not answer(a, request.user, reply):
        messages.info(request, "البند ده حد من الإدارة رد عليه قبلك.")
        return redirect(back)
    messages.success(request, f"اتقفل «{a.line.item_name[:50]}» واتبلّغ مدير الفرع.")
    return redirect(back)
