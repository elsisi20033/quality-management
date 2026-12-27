"""«البلاغات»: the list, one claim's page (its buttons are in buttons.py), deleting one, and the card on the dashboard."""
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import undo
from ..models import Branch, Claim, ClaimSettings, Evaluation, MaintenanceType
from ..permissions import allowed_branches, can, require, scope_reports
from .buttons import actions
from .charge import charge_departments, item_groups
from .common import departments_for, may_confirm, may_work, ready_kinds, visible, workable
from .who_agrees import _agrees, approvers, how_many
from .who_charges import _charges, chargeable, chargers, waits_for_quality
from .others import open_items

MOST_ROWS = 200
TABS = [("approve", "مستنية موافقة"), ("open", "عند الإدارات"), ("late", "متأخرة"), ("fixed", "مستنية التأكيد"),
        ("closed", "اتقفلت")]
QUALITY_TAB = ("charge", "مستنية تحديد الجودة")   # only for whoever decides


def _in_tab(claims, tab):
    if tab == "closed":
        return claims.filter(state__in=("closed", "rejected")).order_by("-closed_at")
    if tab == "approve":   # waiting for approval, or back with the opener for details
        return claims.filter(state__in=("approve", "info")).order_by("opened_at")
    if tab == "charge":
        return claims.filter(pk__in=chargeable().filter(charge="").values("pk")).order_by("opened_at")
    if tab == "fixed":
        return claims.filter(state="fixed").order_by("fixed_at")
    if tab == "late":
        return claims.filter(state__in=Claim.TIMED, deadline__lt=timezone.now()).order_by("deadline")
    return claims.filter(state__in=Claim.WITH_DEPT).order_by("deadline")


@require("claim.view")
def claims_list(request):
    mine = visible(request.user)
    branches = allowed_branches(request.user, Branch.objects.filter(active=True))
    picked = request.GET.get("branch", "")
    branch = branches.filter(pk=picked).first() if picked.isdigit() else None
    if branch:
        mine = mine.filter(branch=branch)
    kind = request.GET.get("kind") if request.GET.get("kind") in dict(Claim.KINDS) else ""
    if kind:
        mine = mine.filter(kind=kind)
    tabs = [*TABS, QUALITY_TAB] if can(request.user, "claim_charge.edit") else TABS
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(tabs) else "open"
    return render(request, "quality/claims/list.html", {
        "rows": _in_tab(mine, tab)[:MOST_ROWS], "tab": tab, "branch": branch, "branches": branches, "kind": kind,
        "kinds": Claim.KINDS,
        "tabs": [(key, label, _in_tab(mine, key).count()) for key, label in tabs],
        "others": open_items(request.user, branch) if tab == "open" and kind in ("", "maintenance") else [],
        "ready": ready_kinds()})


def _maintenance_types(user, claim):
    """The types to pick from on the claim's page, for whoever sorts the maintenance problems (quality/maint/)."""
    from .. import maint   # here: maint is made from the claims
    if not maint.may_sort(user, claim):
        return []
    return MaintenanceType.objects.filter(Q(active=True) | Q(pk=claim.maint_type_id))


@require("claim.view")
def claim_detail(request, pk):
    claim = get_object_or_404(visible(request.user), pk=pk)
    seen = scope_reports(request.user, Evaluation.objects.filter(lines__claim=claim)).distinct()
    photos = list(claim.photos.all())
    may = actions(request.user, claim)
    return render(request, "quality/claims/detail.html", {
        "c": claim, "events": claim.events.select_related("user"),
        "before": [p for p in photos if not p.after], "after": [p for p in photos if p.after],
        "visits": seen.select_related("branch"),   # where the supervisor found the same problem
        "may": may, "departments": departments_for(claim) if "route" in may else [],
        "waits_for": approvers(claim) if claim.state == "approve" else [],
        "charge_groups": item_groups(claim.branch) if "charge" in may else [],
        "charge_moves": ClaimSettings.get().charge_moves and claim.state == "new",
        "charge_departments": charge_departments() if "charge" in may else [],
        "quality": chargers(claim) if waits_for_quality(claim) else [],
        "maint_types": _maintenance_types(request.user, claim), "maint_key": f"c{claim.pk}",
        "can_delete": can(request.user, "claim.delete"),
        "max_photos": ClaimSettings.get().max_photos, "today": timezone.localdate(),
        "others": [] if not claim.is_maintenance or claim.dept_id or not may_work(request.user, claim) else open_items(request.user, claim.branch)})


@require_POST
@require("claim.delete")
def claim_delete(request, pk):
    get_object_or_404(visible(request.user), pk=pk).delete()   # a copy goes to «المحذوفات»
    undo.deleted(request, "البلاغ اتمسح.")
    return redirect("claims")


def dashboard_card(user):
    """What waits on this person, as {name: count}: "approve" (their agreement), "info" (details they have to add),
    "charge" (the quality team's decision),
    "open" and "late" (with their department), "fixed" (their confirmation). None when nothing does."""
    if not can(user, "claim.view"):
        return None
    mine, ours = visible(user), workable(user)
    card = {
        "approve": how_many(user, mine.filter(state="approve"), _agrees),
        "info": mine.filter(state="info", opened_by=user).count(),
        "charge": (how_many(user, _in_tab(mine, "charge"), _charges)
                   if can(user, "claim_charge.edit") else 0),
        "open": _in_tab(ours, "open").count(),
        "late": ours.filter(state__in=Claim.WITH_DEPT, deadline__lt=timezone.now()).count(),
        "fixed": sum(1 for c in mine.filter(state="fixed") if may_confirm(user, c)) if can(user, "claim.edit") else 0,
    }
    return card if any(card.values()) else None
