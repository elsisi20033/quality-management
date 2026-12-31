"""The bar on top of every page for the call centre («stockout_bar.view»): each product that is out now
with its branches. An open page asks for it again every few seconds (static/quality/stockouts.js).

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


def by_product(found):
    """[{"name", "places"}]: each product once, with the branches it is out in. The one out the longest comes first."""
    products = {}
    for out in found:
        products.setdefault(out.product_name, set()).add(out.branch)
    return [{"name": name, "places": [branch.name for branch in sorted(places, key=lambda one: (one.order, one.name))]}
            for name, places in products.items()]


def bar_rows(request):
    """bar_start with "url" (the page behind «التفاصيل», "" for who may not open it), "products" (by_product) and "more"
    (how many products didn't fit), or None when there is nothing to show. The times are on the page only."""
    user = request.user
    s = settings()
    if not s.enabled or not can(user, "stockout_bar.view"):
        return None
    found = list(open_now(user))
    if not found:
        return None
    products = by_product(found)
    return {**bar_start(request, found, s.bar_title, s.can_hide, HIDDEN), "count": len(products),
            "url": reverse("stockouts") if can(user, "stockout.view") else "",
            "products": products[:s.bar_products], "more": max(0, len(products) - s.bar_products)}


@require_GET
@require("stockout_bar.view")
def stockout_bar(request):
    """The bar alone. Empty when nothing is out."""
    response = render(request, "quality/stockouts/_bar.html", {"bar": bar_rows(request)})
    response["Cache-Control"] = "no-store"
    return response
