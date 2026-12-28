"""The bar on top of every page for the call centre («stockout_bar.view»): what is out now, by branch. An open page
asks for it again every few seconds (static/quality/stockouts.js).

A person may hide it: it becomes one thin line, on this device only. The cookie HIDDEN keeps which products were out then,
so the bar comes back by itself when another one runs out."""
from django.shortcuts import render
from django.views.decorators.http import require_GET

from ..permissions import can, require
from .common import open_now, settings


HIDDEN = "out_hidden"   # the cookie: «person-1.2.3», written by stockouts.js from the bar's key


def _is_hidden(cookie, user, found):
    """Whether this person hid the bar and nothing ran out since."""
    person, _, hidden = cookie.partition("-")
    return person == str(user.pk) and {str(out.pk) for out in found} <= set(hidden.split("."))


def bar_rows(request):
    """{"title", "count", "key", "can_hide", "hidden", "branches": [{"name", "rows", "more"}]}, or None when there is
    nothing to show."""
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
    hidden = s.can_hide and _is_hidden(request.COOKIES.get(HIDDEN, ""), user, found)
    key = f"{user.pk}-{'.'.join(str(out.pk) for out in found)}"
    return {"title": s.bar_title, "count": len(found), "key": key, "can_hide": s.can_hide, "hidden": hidden, "branches": [
        {"name": branch.name, "rows": rows[:s.bar_products], "more": max(0, len(rows) - s.bar_products)}
        for branch, rows in sorted(branches.items(), key=lambda pair: (pair[0].order, pair[0].name))]}


@require_GET
@require("stockout_bar.view")
def stockout_bar(request):
    """The bar alone. Empty when nothing is out."""
    response = render(request, "quality/stockouts/_bar.html", {"bar": bar_rows(request)})
    response["Cache-Control"] = "no-store"
    return response
