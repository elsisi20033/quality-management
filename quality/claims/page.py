"""«الكليمات»: the list, one claim's page with its buttons, deleting one, and the card on the dashboard."""
import datetime

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import Branch, Claim, ClaimSettings
from ..permissions import allowed_branches, can, require, scope_reports
from ..models import Evaluation
from .common import is_ready, may_open, may_work, visible
from .flow import confirm, reopen, work
from .form_page import read_photos
from .others import open_items

MOST_ROWS = 200
TABS = [("open", "عند الصيانة"), ("late", "متأخرة"), ("fixed", "مستنية تأكيد الفرع"), ("closed", "اتقفلت")]


def _in_tab(claims, tab):
    if tab == "closed":
        return claims.filter(state="closed").order_by("-closed_at")
    if tab == "fixed":
        return claims.filter(state="fixed").order_by("fixed_at")
    claims = claims.filter(state__in=Claim.WITH_MAINTENANCE).order_by("deadline")
    return claims.filter(deadline__lt=timezone.now()) if tab == "late" else claims


@require("claim.view")
def claims_list(request):
    mine = visible(request.user)
    branches = allowed_branches(request.user, Branch.objects.filter(active=True))
    picked = request.GET.get("branch", "")
    branch = branches.filter(pk=picked).first() if picked.isdigit() else None
    if branch:
        mine = mine.filter(branch=branch)
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(TABS) else "open"
    return render(request, "quality/claims/list.html", {
        "rows": _in_tab(mine, tab)[:MOST_ROWS], "tab": tab, "branch": branch, "branches": branches,
        "tabs": [(key, label, _in_tab(mine, key).count()) for key, label in TABS],
        "others": open_items(request.user, branch) if tab == "open" else [], "ready": is_ready()})


@require("claim.view")
def claim_detail(request, pk):
    claim = get_object_or_404(visible(request.user), pk=pk)
    seen = scope_reports(request.user, Evaluation.objects.filter(lines__claim=claim)).distinct()
    photos = list(claim.photos.all())
    return render(request, "quality/claims/detail.html", {
        "c": claim, "events": claim.events.select_related("user"),
        "before": [p for p in photos if not p.after], "after": [p for p in photos if p.after],
        "visits": seen.select_related("branch"),   # where the supervisor found the same problem
        "can_work": may_work(request.user, claim) and claim.with_maintenance,
        "can_confirm": may_open(request.user, claim.branch) and claim.state == "fixed",
        "can_delete": can(request.user, "claim.delete"),
        "max_photos": ClaimSettings.get().max_photos, "today": timezone.localdate(),
        "others": open_items(request.user, claim.branch) if may_work(request.user, claim) else []})


def _work(request, claim):
    """Maintenance's form: its errors, or [] once it is saved."""
    state, note = request.POST.get("state"), request.POST.get("note", "").strip()
    if state not in ("working", "parts", "fixed"):
        return ["اختار الحالة."]
    due = None
    if state != "fixed":
        try:
            due = datetime.date.fromisoformat(request.POST.get("due", ""))
        except ValueError:
            return ["حدد ميعاد الإصلاح."]
        if due < timezone.localdate() and due != claim.due:
            return ["ميعاد الإصلاح لازم يكون النهارده أو بعده."]
    photos, errors = read_photos(request.FILES.getlist("photos"), ClaimSettings.get())
    if not errors:
        work(claim, request.user, state, due, note, photos)
    return errors


@require_POST
@require("claim.view")
def claim_act(request, pk):
    """The buttons of a claim's page: `do` = work (maintenance), confirm or reopen (the branch)."""
    claim = get_object_or_404(visible(request.user), pk=pk)
    do = request.POST.get("do")
    if do == "work" and may_work(request.user, claim) and claim.with_maintenance:
        errors = _work(request, claim)
    elif do == "confirm" and may_open(request.user, claim.branch) and claim.state == "fixed":
        confirm(claim, request.user)
        errors = []
    elif do == "reopen" and may_open(request.user, claim.branch) and claim.state == "fixed":
        reason = request.POST.get("reason", "").strip()
        errors = [] if reason else ["اكتب إيه اللي لسه مش شغال."]
        if reason:
            reopen(claim, request.user, reason)
    else:
        errors = ["الكليم اتغيّر أو الخطوة دي مش من صلاحيتك. راجع حالته دلوقتي."]
    for e in errors:
        messages.error(request, e)
    if not errors:
        messages.success(request, "اتحفظ.")
    return redirect("claim_detail", pk=pk)


@require_POST
@require("claim.delete")
def claim_delete(request, pk):
    get_object_or_404(visible(request.user), pk=pk).delete()   # a copy goes to «المحذوفات»
    messages.success(request, "الكليم اتمسح، وتقدر ترجّعه من المحذوفات.")
    return redirect("claims")


def dashboard_card(user):
    """What waits on this person: {"open", "late"} for maintenance, {"fixed"} for the branch. None when nothing."""
    if not can(user, "claim.view"):
        return None
    mine = visible(user)
    card = {}
    if can(user, "claim_work.edit"):
        card = {"open": _in_tab(mine, "open").count(), "late": _in_tab(mine, "late").count()}
    if can(user, "claim.edit"):
        card["fixed"] = _in_tab(mine, "fixed").count()
    return card if any(card.values()) else None
