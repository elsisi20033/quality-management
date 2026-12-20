"""«أنواع الأسباب»: the cause types the branch manager picks from in each corrective-action item, and the department
each one sends the item to. Added, renamed, ordered, switched off and deleted here (a deleted one goes to
«المحذوفات»; the items that used it keep their text, only their type is emptied)."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.shortcuts import redirect, render

from ..models import CauseType, Department
from ..permissions import can, require


@require("approval_settings.view")
def cause_types(request):
    if request.method == "POST":
        action = request.POST.get("action", "")
        if not can(request.user, "approval_settings.edit"):
            raise PermissionDenied
        try:
            _post(request, action)
        except IntegrityError:
            messages.error(request, "الاسم ده موجود قبل كده.")
        return redirect("cause_types")
    return render(request, "quality/causes/types.html", {
        "types": CauseType.objects.select_related("department"),
        "departments": Department.objects.filter(active=True),
        "can_edit": can(request.user, "approval_settings.edit"),
    })


def _department(raw):
    return Department.objects.filter(pk=raw).first() if raw and raw.isdigit() else None


def _post(request, action):
    post = request.POST
    name = " ".join(post.get("name", "").split())[:80]
    if action == "add":
        if not name:
            messages.error(request, "اكتب اسم نوع السبب.")
            return
        last = CauseType.objects.order_by("-order").values_list("order", flat=True).first() or 0
        CauseType.objects.create(name=name, department=_department(post.get("department")),
                                 help=post.get("help", "").strip()[:200], order=last + 1)
        messages.success(request, f"اتضاف «{name}».")
        return
    t = CauseType.objects.filter(pk=post.get("id")).first()
    if t is None:
        return
    if action == "save":
        if not name:
            messages.error(request, "الاسم مينفعش يبقى فاضي.")
            return
        t.name, t.department = name, _department(post.get("department"))
        t.help, t.active = post.get("help", "").strip()[:200], bool(post.get("active"))
        order = post.get("order", "")
        t.order = int(order) if order.isdigit() else t.order
        t.save()
        messages.success(request, f"اتحفظ «{t.name}».")
    elif action == "delete":
        t.delete()
        messages.success(request, f"اتمسح «{t.name}» (موجود في المحذوفات لو احتجته).")
