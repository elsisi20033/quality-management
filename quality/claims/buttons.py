"""The buttons of a claim's page: each one checks that this person may do that step now, then does it."""
import datetime

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import Claim, ClaimSettings
from ..permissions import can, require
from . import approval, charge, flow
from .common import MOST_TEXT, departments_for, may_confirm, may_work, visible
from .form_problem import read_photos
from .who_agrees import may_approve
from .who_charges import may_charge


def actions(user, claim):
    """What `user` may do with `claim` now: a set of the names in STEPS."""
    out = set()
    if may_approve(user, claim):
        out |= {"route", "ask", "refuse"}
    if claim.state == "info" and claim.opened_by_id == user.pk and can(user, "claim.edit"):
        out.add("details")
    if claim.with_dept and may_work(user, claim):
        out |= {"work", "give_back"} if claim.dept_id else {"work"}   # maintenance has nobody to give its own back to
    if may_charge(user, claim):
        out.add("charge")
    if claim.state == "fixed" and may_confirm(user, claim):
        out |= {"confirm", "reopen"}
    return out


def _reason(request, missing):
    """(what was written, [the error when nothing was])."""
    text = request.POST.get("reason", "").strip()
    return text, [] if text else [missing]


def _with_reason(step, missing):
    """A button that only needs a written reason."""
    def do(request, claim):
        reason, errors = _reason(request, missing)
        if not errors:
            step(claim, request.user, reason)
        return errors
    return do


def _route(request, claim):
    choices = departments_for(claim)
    dept = next((d for d in choices if str(d.pk) == request.POST.get("dept")), None)
    if dept is None and len(choices) == 1 and "dept" not in request.POST:   # nothing to pick from
        dept = choices[0]
    if dept is None:
        return ["اختار الإدارة اللي البلاغ هيروح لها."]
    approval.route(claim, request.user, dept, request.POST.get("note", "").strip())
    return []


def _details(request, claim):
    text, errors = _reason(request, "اكتب التفاصيل المطلوبة.")
    photos, wrong = read_photos(request.FILES.getlist("photos"), ClaimSettings.get())
    if len(claim.problem) + len(text) > MOST_TEXT:
        errors = [*errors, f"التفاصيل طويلة. أقصى طول للبلاغ كله {MOST_TEXT} حرف."]
    if not errors and not wrong:
        approval.add_details(claim, request.user, text, photos)
    return errors + wrong


def _work(request, claim):
    """The department's answer: its state, and the day it will be done."""
    state, note = request.POST.get("state"), request.POST.get("note", "").strip()
    if state not in ("working", "parts", "fixed"):
        return ["اختار الحالة."]
    due = None
    if state != "fixed":
        try:
            due = datetime.date.fromisoformat(request.POST.get("due", ""))
        except ValueError:
            return ["حدد الميعاد."]
        if due < timezone.localdate() and due != claim.due:
            return ["الميعاد لازم يكون النهارده أو بعده."]
    files = request.FILES.getlist("photos")
    if state == "fixed" and claim.policy.photo_after and not files:
        return ["صوّر بعد الحل: الصورة مطلوبة."]
    photos, errors = read_photos(files, ClaimSettings.get())
    if not errors:
        flow.work(claim, request.user, state, due, note, photos)
    return errors


def _charge(request, claim):
    """The quality team's decision: every `item` («none» when no item is affected) and `charge` («branch» or a department)."""
    picked, on = [p for p in request.POST.getlist("item") if p], request.POST.get("charge", "")
    groups = charge.item_groups(claim.branch)
    items = [charge.find_item(groups, pk) for pk in dict.fromkeys(picked) if pk != "none"]   # each one once
    dept = next((d for d in charge.charge_departments() if str(d.pk) == on), None)
    errors = []
    if not picked:
        errors.append("اختار البند المتأثر، أو «مفيش بند متأثر».")
    if None in items:   # stopped, or given to a department, since the page was opened
        errors.append("بند من اللي اخترتهم مبقاش موجود في تقييم الفرع. اختار تاني.")
    if len(items) > 1 and not ClaimSettings.get().many_items:
        errors.append("اختار بند واحد بس.")
    if dept is None and on != "branch":
        errors.append("اختار البلاغ يتحمّل على مين.")
    if not errors:
        charge.decide(claim, request.user, items, dept, request.POST.get("note", "").strip())
    return errors


def _confirm(request, claim):
    flow.confirm(claim, request.user)
    return []


STEPS = {   # the button's name: what it does, returning its errors
    "route": _route,
    "ask": _with_reason(approval.ask_details, "اكتب إيه التفاصيل الناقصة."),
    "refuse": _with_reason(approval.refuse, "اكتب سبب الرفض."),
    "details": _details,
    "work": _work,
    "give_back": _with_reason(approval.give_back, "اكتب ليه البلاغ مش تبع إدارتك."),
    "charge": _charge,
    "confirm": _confirm,
    "reopen": _with_reason(flow.reopen, "اكتب إيه اللي لسه متحلش."),
}


def back_places():
    """The tabs of «الاعتماد» a button pressed there goes back to."""
    return {"all", *dict(Claim.KINDS)}


@require_POST
@require("claim.view")
@transaction.atomic
def claim_act(request, pk):
    """Does the step named by `do`. The claim is locked first: of two people pressing at once, the second sees what
    the first did."""
    get_object_or_404(visible(request.user), pk=pk)
    claim = Claim.objects.select_for_update().get(pk=pk)
    do = request.POST.get("do")
    if do in actions(request.user, claim):
        errors = STEPS[do](request, claim)
    else:
        errors = ["البلاغ اتغيّر أو الخطوة دي مش من صلاحيتك. راجع حالته دلوقتي."]
    for e in errors:
        messages.error(request, e)
    if not errors:
        messages.success(request, "اتحفظ.")
    if request.POST.get("back") in back_places():
        return redirect(f"{reverse('approvals')}?show={request.POST['back']}")
    # whoever gave it back may not see it any more
    if not visible(request.user).filter(pk=pk).exists():
        return redirect("claims")
    return redirect("claim_detail", pk=pk)
