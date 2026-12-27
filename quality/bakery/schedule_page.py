"""«الإعدادات › أوردرات العيش › الجدول الثابت»: how much of each bread every branch gets, in the orders that have a fixed
schedule."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..models import BakeryRound, BakerySettings, BreadStanding, BreadType
from ..permissions import require
from .common import bread_branches
from .times import time_words


def _typed(request, most):
    """{(branch, bread): quantity} from the form, or None when one isn't a number up to `most`."""
    out = {}
    for branch in bread_branches():
        for bread in BreadType.objects.filter(active=True):
            value = request.POST.get(f"q_{branch.pk}_{bread.pk}")
            if value is None:
                continue
            value = value.strip() or "0"
            if not value.isdecimal() or len(value) > 9 or int(value) > most:
                return None
            out[branch.pk, bread.pk] = int(value)
    return out


@transaction.atomic
def _save(bakery_round, quantities):
    for (branch, bread), quantity in quantities.items():
        BreadStanding.objects.update_or_create(round=bakery_round, branch_id=branch, bread_id=bread,
                                               defaults={"quantity": quantity})


def _tables():
    """[{"round", "rows": [{"branch", "cells": [{"bread", "quantity"}]}], "totals"}] for the orders with a schedule."""
    s, branches = BakerySettings.get(), list(bread_branches())
    breads = list(BreadType.objects.filter(active=True))
    now = {(x.round_id, x.branch_id, x.bread_id): x.quantity for x in BreadStanding.objects.all()}
    rounds = sorted(BakeryRound.objects.filter(active=True, fixed=True), key=lambda r: (r.time < s.day_start, r.time))
    return [{"round": r,
             "rows": [{"branch": branch, "cells": [{"bread": bread, "quantity": now.get((r.pk, branch.pk, bread.pk), 0)}
                                                   for bread in breads]} for branch in branches],
             "totals": [{"bread": bread, "quantity": sum(now.get((r.pk, branch.pk, bread.pk), 0) for branch in branches)}
                        for bread in breads]} for r in rounds]


@require("bakery_settings.edit")
def bakery_schedule(request):
    if request.method == "POST":
        bakery_round = get_object_or_404(BakeryRound, pk=request.POST.get("round"))
        most = BakerySettings.get().most
        quantities = _typed(request, most)
        if quantities is None:
            messages.error(request, f"الكمية لازم تكون رقم من \u20680\u2069 لحد \u2068{most}\u2069. متحفظش حاجة.")
        else:
            _save(bakery_round, quantities)
            messages.success(request, f"اتحفظ جدول أوردر {time_words(bakery_round.time)}.")
        return redirect(reverse("bakery_schedule") + f"#r{bakery_round.pk}")
    return render(request, "quality/bakery/schedule.html", {"tables": _tables()})
