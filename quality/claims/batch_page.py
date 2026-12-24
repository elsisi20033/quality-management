"""«بلاغ مجمع»: the claims a branch sent together, on one page, and approving several of them at once. Each claim still
goes through its own steps (approval.py)."""
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..models import Claim, ClaimBatch
from ..permissions import require
from . import approval
from .buttons import back_places
from .common import departments_for, visible
from .who_agrees import may_approve

OVER = ("closed", "rejected")


def waiting(user, claims):
    """Those of `claims` that wait for this person's approval, each with the departments it may go to (`choices`)."""
    mine = [c for c in claims if may_approve(user, c)]
    for c in mine:
        c.choices = departments_for(c)
    return mine


@require("claim.view")
def claim_batch(request, pk):
    """Only the claims this person may see: a staff claim among them may be hidden from maintenance."""
    batch = get_object_or_404(ClaimBatch.objects.select_related("branch", "opened_by"), pk=pk)
    claims = list(visible(request.user).filter(batch=batch).order_by("pk"))
    if not claims:
        raise Http404
    over = sum(c.state in OVER for c in claims)
    return render(request, "quality/claims/batch.html", {
        "batch": batch, "claims": claims, "over": over, "late": sum(c.late for c in claims),
        "pct": round(over * 100 / len(claims)), "mine": waiting(request.user, claims)})


def _decide(request, claim, do, reason):
    """Does the step on one claim. Returns what is wrong, or ""."""
    if do == "route":
        choices = departments_for(claim)
        picked = request.POST.get(f"dept_{claim.pk}")
        dept = choices[0] if len(choices) == 1 else next((d for d in choices if str(d.pk) == picked), None)
        if dept is None:
            return "اختار الإدارة اللي البلاغ هيروح لها."
        approval.route(claim, request.user, dept)
    elif do == "ask":
        approval.ask_details(claim, request.user, reason)
    else:
        approval.refuse(claim, request.user, reason)
    return ""


@require_POST
@require("claim.view")
@transaction.atomic
def claim_batch_act(request, pk):
    """Approves, refuses or asks for details about the picked claims of the batch, locked first (as buttons.claim_act)."""
    do, reason = request.POST.get("do"), request.POST.get("reason", "").strip()
    picked = [int(v) for v in request.POST.getlist("claims") if v.isdecimal()]
    seen = visible(request.user).filter(batch=pk, pk__in=picked).values("pk")
    claims = list(Claim.objects.select_for_update().filter(pk__in=seen).order_by("pk"))
    back = request.POST.get("back")
    page = f"{reverse('approvals')}?show={back}" if back in back_places() else reverse("claim_batch", args=[pk])
    if do not in ("route", "ask", "refuse") or not claims:
        messages.error(request, "اختار بلاغ واحد على الأقل.")
        return redirect(page)
    if do != "route" and not reason:
        messages.error(request, "اكتب السبب أو التفاصيل الناقصة.")
        return redirect(page)
    done = 0
    for claim in claims:
        wrong = (_decide(request, claim, do, reason) if may_approve(request.user, claim)
                 else "البلاغ اتغيّر أو الخطوة دي مش من صلاحيتك.")
        if wrong:
            messages.error(request, f"{claim.equipment}: {wrong}")
        done += not wrong
    if done:
        messages.success(request, f"اتحفظ (\u2066{done}\u2069).")
    # nothing of it may be left for this person to see
    if back not in back_places() and not visible(request.user).filter(batch=pk).exists():
        return redirect("claims")
    return redirect(page)
