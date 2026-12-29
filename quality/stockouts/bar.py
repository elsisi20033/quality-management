"""The bar on top of every page for the call centre («stockout_bar.view»): what is out now, by branch. An open page
asks for it again every few seconds (static/quality/stockouts.js).

A person may hide it: it becomes one thin line, on this device only. The cookie HIDDEN keeps which products were out then,
so the bar comes back by itself when another one runs out."""
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from ..permissions import can, require
from .common import open_now, settings


HIDDEN = "out_hidden"   # the cookie: «person-1.2.3», written by stockouts.js from the bar's key


def bar_start(request, found, title, can_hide, cookie):
    """What every bar needs (also the one of «توقف العمل»). `found`: the records it shows; `cookie`: where this device
    keeps what the person hid. Hidden lasts until something new is found."""
    person, _, before = request.COOKIES.get(cookie, "").partition("-")
    mine, now = str(request.user.pk), [str(one.pk) for one in found]
    hidden = can_hide and person == mine and set(now) <= set(before.split("."))
    return {"title": title, "count": len(found), "key": f"{mine}-{'.'.join(now)}", "can_hide": can_hide, "hidden": hidden}


def bar_rows(request):
    """bar_start with "url" (the page behind «التفاصيل», "" for who may not open it) and "branches": [{"name", "rows",
    "more"}], or None when there is nothing to show."""
    user = request.user
    s = settings()
    if not s.enabled or not can(user, "stockout_bar.view"):
        return None
    branches = {}
    found = list(open_now(user))
    for out in found:
        branches.setdefault(out.branch, []).append(out)
    if not found:
        return None
    return {**bar_start(request, found, s.bar_title, s.can_hide, HIDDEN),
            "url": reverse("stockouts") if can(user, "stockout.view") else "", "branches": [
        {"name": branch.name, "rows": rows[:s.bar_products], "more": max(0, len(rows) - s.bar_products)}
        for branch, rows in sorted(branches.items(), key=lambda pair: (pair[0].order, pair[0].name))]}


@require_GET
@require("stockout_bar.view")
def stockout_bar(request):
    """The bar alone. Empty when nothing is out."""
    response = render(request, "quality/stockouts/_bar.html", {"bar": bar_rows(request)})
    response["Cache-Control"] = "no-store"
    return response
