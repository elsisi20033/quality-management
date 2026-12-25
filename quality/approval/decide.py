"""Approving or rejecting a report, and what the report page shows about its approval."""
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from .. import workflow
from ..models import Evaluation
from ..templatetags.quality_tags import duration_ar
from .stages import stages


def approval_context(user, e):
    """What the detail page shows about the visit's approval and what this user may do now."""
    if not e.status or e.deleted_at:
        return {"flow": None}
    approver = workflow.may_approve(user, e)
    actions = list(e.actions.all()) if e.status != "pending" else []
    return {"flow": {
        "stages": stages(e, actions),
        "label": e.status_label,
        "took": duration_ar(e.closed_at - e.created_at) if e.status == "closed" and e.closed_at else "",
        "time_left": workflow.time_left_label(e.deadline) if e.deadline else "",
        "can_decide": approver and e.status == "pending",
        # a visit approved automatically can still be sent back while the branch manager hasn't sent the action
        "can_send_back": approver and e.status == "capa" and e.auto_approved,
        "can_capa": e.status in ("capa", "capa_returned") and workflow.may_write_capa(user, e),
        "can_review": e.status == "capa_review" and workflow.may_review_capa(user, e),
        "can_ops": e.status == "capa_ops" and workflow.may_ops_review(user, e),
        "actions": len(actions),
        "todo": sum(1 for a in actions if not a.settled),
        "rejected_twice": approver and e.returns >= 2 and e.status in ("pending", "returned"),
    }}


def _visit(request, pk):
    return get_object_or_404(workflow.scope_for(request.user, Evaluation.objects.all())
                             .select_related("branch", "created_by", "approved_by"), pk=pk)


def _next_page(request, pk):
    """Back to the list when it was approved from there (`back`: the list's tab), else to the report."""
    tab = request.POST.get("back", "")
    return redirect(f"{reverse('approvals')}?{urlencode({'show': tab})}") if tab else redirect("detail", pk=pk)


def decide(request, pk):
    """The quality manager approves a visit, or sends it back to its supervisor with a reason."""
    e = _visit(request, pk)
    if request.method != "POST":
        return redirect("detail", pk=pk)
    if not workflow.may_approve(request.user, e):
        raise PermissionDenied
    action = request.POST.get("action")
    reason = request.POST.get("reason", "").strip()
    request.user.on_behalf_of = workflow.on_behalf(request.user, e, "approve")
    with transaction.atomic():
        e = Evaluation.objects.select_for_update(of=("self",)).select_related("branch", "created_by").get(pk=e.pk)
        if action == "approve" and e.status == "pending":
            workflow.approve(e, request.user)
            messages.success(request, "تم اعتماد الزيارة." + (" ووصلت لمدير الفرع للإجراء التصحيحي."
                                                             if e.status == "capa" else " ومفيش أخطاء فاتقفلت."))
        elif action == "reject" and (e.status == "pending" or (e.status == "capa" and e.auto_approved)):
            if not reason:
                messages.error(request, "اكتب سبب الرفض بالتحديد علشان المشرف يعرف يعدّل إيه.")
            else:
                workflow.reject_visit(e, request.user, reason)
                pol = workflow.policy(e.kind)
                messages.success(request, f"الزيارة رجعت للمشرف ومعاه {pol.fix_hours} ساعة يعدّلها.")
        else:
            messages.info(request, f"الزيارة دي حالتها دلوقتي «{e.status_label}».")
    return _next_page(request, pk)
