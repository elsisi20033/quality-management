"""«الإعدادات › أوردرات العيش › الجدول الثابت»: one branch at a time, how much of each bread it gets on every day of the
week, in the orders that have a fixed schedule. The operations write it for their branches, and the production for all of them."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from ..models import WEEK_ORDER, WEEKDAYS, BakeryRound, BakerySettings, BreadStanding, BreadType
from ..permissions import require
from .common import schedule_branches, settings
from .make_page import page_title
from .sheet import breads_of


def _fixed_rounds():
    """The orders with a fixed schedule, by the working day: 6 in the morning first, midnight last."""
    day_start = BakerySettings.get().day_start
    rounds = BakeryRound.objects.filter(active=True, fixed=True).prefetch_related("groups")
    return sorted(rounds, key=lambda r: (r.time < day_start, r.time))


def _places():
    """[(bread, the orders with a fixed schedule that carry it)], without the breads no such order carries."""
    rounds, breads = _fixed_rounds(), list(BreadType.objects.filter(active=True).select_related("group"))
    places = [(bread, [r for r in rounds if bread in breads_of(r, breads)]) for bread in breads]
    return [(bread, its) for bread, its in places if its]


def _saved(branch):
    """{(round, bread, weekday): its row} of this branch."""
    return {(x.round_id, x.bread_id, x.weekday): x for x in BreadStanding.objects.filter(branch=branch)}


def _tables(branch):
    """A table for each bread: [{"bread", "rows": [{"round", "cells": [{"name", "day", "quantity"}]}]}]. `name` is the
    cell's name in the form."""
    saved, tables = _saved(branch), []
    for bread, rounds in _places():
        rows = []
        for bakery_round in rounds:
            cells = []
            for day in WEEK_ORDER:
                row = saved.get((bakery_round.pk, bread.pk, day))
                cells.append({"name": f"q_{bakery_round.pk}_{bread.pk}_{day}", "day": WEEKDAYS[day],
                              "quantity": row.quantity if row else 0})
            rows.append({"round": bakery_round, "cells": cells})
        tables.append({"bread": bread, "rows": rows})
    return tables


def _typed(request, most):
    """{(round, bread, weekday): quantity} from the form, or None when one isn't a number up to `most`."""
    out = {}
    for bread, rounds in _places():
        for bakery_round in rounds:
            for day in WEEK_ORDER:
                value = request.POST.get(f"q_{bakery_round.pk}_{bread.pk}_{day}")
                if value is None:   # an order or a bread added after the page was opened: as it was
                    continue
                value = value.strip() or "0"
                if not value.isdecimal() or len(value) > 9 or int(value) > most:
                    return None
                out[bakery_round.pk, bread.pk, day] = int(value)
    return out


@transaction.atomic
def _save(branch, quantities):
    """Write only what changed, so the system log says just that."""
    saved = _saved(branch)
    for place, quantity in quantities.items():
        row = saved.get(place)
        if quantity != (row.quantity if row else 0):
            bakery_round, bread, day = place
            BreadStanding.objects.update_or_create(round_id=bakery_round, bread_id=bread, weekday=day, branch=branch,
                                                   defaults={"quantity": quantity})


@require("bread_schedule.edit")
def bakery_schedule(request):
    branches = list(schedule_branches(request.user))
    chosen = request.POST.get("branch") or request.GET.get("branch", "")
    branch = next((b for b in branches if str(b.pk) == chosen), None)
    if request.method == "POST":
        most = BakerySettings.get().most
        quantities = _typed(request, most)
        if branch is None:
            messages.error(request, "الفرع ده مش موجود.")
            return redirect("bakery_schedule")
        if quantities is None:
            messages.error(request, f"الكمية لازم تكون رقم من \u20680\u2069 لحد \u2068{most}\u2069. متحفظش حاجة.")
        else:
            _save(branch, quantities)
            messages.success(request, f"اتحفظ جدول عيش {branch.name}.")
        return redirect(reverse("bakery_schedule") + f"?branch={branch.pk}")
    branch = branch or (branches[0] if branches else None)
    return render(request, "quality/bakery/schedule.html", {
        "branches": branches, "branch": branch, "tables": _tables(branch) if branch else [],
        "days": [WEEKDAYS[day] for day in WEEK_ORDER], "s": settings(),
        "make_title": page_title(request.user)})
