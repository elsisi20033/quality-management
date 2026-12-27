"""The big bar on top of every page for the call centre («stockout_bar.view»): what is out now, by branch. An open page
asks for it again every few seconds (static/quality/stockouts.js)."""
from django.shortcuts import render
from django.views.decorators.http import require_GET

from ..permissions import can, require
from .common import open_now, settings


def bar_rows(user):
    """{"title", "count", "branches": [{"name", "rows", "more"}]}, or None when there is nothing to show."""
    s = settings()
    if not s.enabled or not can(user, "stockout_bar.view"):
        return None
    branches = {}
    found = list(open_now(user))
    for out in found:
        branches.setdefault(out.branch, []).append(out)
    if not found:
        return None
    return {"title": s.bar_title, "count": len(found), "branches": [
        {"name": branch.name, "rows": rows[:s.bar_products], "more": max(0, len(rows) - s.bar_products)}
        for branch, rows in sorted(branches.items(), key=lambda pair: (pair[0].order, pair[0].name))]}


@require_GET
@require("stockout_bar.view")
def stockout_bar(request):
    """The bar alone. Empty when nothing is out."""
    response = render(request, "quality/stockouts/_bar.html", {"bar": bar_rows(request.user)})
    response["Cache-Control"] = "no-store"
    return response
