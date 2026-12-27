"""The list of the records (محاضر): search by case number, kind or authority, and filter by branch and state."""
from django.db.models import Q
from django.shortcuts import render

from ..models import LegalCase
from ..permissions import allowed_branches, require
from .common import scoped

MOST_ROWS = 200   # on one page; the rest show with a filter


def filtered(rows, branch="", stage="", q=""):
    """`rows` narrowed by what was asked for; an empty or unknown filter changes nothing."""
    if branch.isdigit():
        rows = rows.filter(branch_id=branch)
    if stage in dict(LegalCase.STAGES):
        rows = rows.filter(stage=stage)
    if q:
        rows = rows.filter(Q(partial_no__icontains=q) | Q(appeal_no__icontains=q) | Q(kind__icontains=q)
                           | Q(authority__icontains=q))
    return rows


@require("legal.view", "legal.edit")
def legal_list(request):
    f = {name: request.GET.get(name, "").strip() for name in ("branch", "stage", "q")}
    rows = filtered(scoped(request.user), **f)
    count = rows.count()
    return render(request, "quality/legal/list.html", {
        "f": f, "rows": rows[:MOST_ROWS], "count": count, "hidden": max(0, count - MOST_ROWS),
        "stages": LegalCase.STAGES, "branches": allowed_branches(request.user), "searched": any(f.values())})
