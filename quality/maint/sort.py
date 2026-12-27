"""Saving the type picked for the problems on the maintenance page, or for one claim on its own page.

For every problem the form sends `t-<key>` (the type picked) and `was-<key>` (the type saved when the page was opened).
Only what the person changed is saved, so a page left open doesn't undo what somebody else picked meanwhile."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..claims.flow import log
from ..models import Claim, EvaluationLine, MaintenanceType
from ..permissions import require
from .filters import Filters
from .found import problems


def _changes(post, found):
    """[(problem, its new type)] for what was changed on the form."""
    types = {str(t.pk): t for t in MaintenanceType.objects.filter(active=True)}
    return [(p, types[picked]) for p in found
            if (picked := post.get(f"t-{p.key}", "")) in types and picked != post.get(f"was-{p.key}", "")]


@transaction.atomic
def _save(user, changes):
    claims = {p.record.pk: kind for p, kind in changes if p.is_claim}
    for claim in Claim.objects.select_for_update().filter(pk__in=claims).order_by("pk"):
        claim.maint_type = claims[claim.pk]
        claim.save(update_fields=["maint_type"])
        log(claim, user, f"نوع الصيانة: {claim.maint_type.name}")
    lines = {p.record.pk: kind for p, kind in changes if not p.is_claim}
    for kind in set(lines.values()):
        EvaluationLine.objects.filter(pk__in=[pk for pk, k in lines.items() if k == kind]).update(maint_type=kind)


@require_POST
@require("maint.edit")
def maint_sort(request):
    changes = _changes(request.POST, problems(request.user))
    _save(request.user, changes)
    if changes:
        messages.success(request, f"اتحفظ توجيه (\u2066{len(changes)}\u2069) مشكلة.")
    else:
        messages.info(request, "مفيش حاجة اتغيرت.")
    claim = request.POST.get("claim", "")
    if claim.isdecimal():   # sent from the claim's own page
        return redirect("claim_detail", pk=claim)
    return redirect(reverse("maint") + Filters(request.POST).query())
