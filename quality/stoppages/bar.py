"""The bar on top of every page for who has «stoppage_bar.view»: the places that are stopped now, why and since when. It looks
and works as the bar of the products that ran out (stockouts/bar.py): an open page asks for it again every few seconds
(static/quality/stockouts.js), and a person may hide it until another place stops."""
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from ..models import StoppageSettings
from ..permissions import can, require
from ..stockouts.bar import bar_start
from .common import may_open, open_now

HIDDEN = "stop_hidden"   # the cookie that keeps what the person hid


def refresh_seconds():
    """Every how many seconds an open page asks for the bar (0: it is switched off)."""
    s = StoppageSettings.current()
    return s.refresh_seconds if s.bar_on else 0


def stopped_rows(request):
    """What the bar shows this person: bar_start with "url" and "branches" [{"name", "rows"}], or None when there is nothing to show."""
    s, user = StoppageSettings.current(), request.user
    if not s.bar_on or not can(user, "stoppage_bar.view"):
        return None
    found = list(open_now(user))
    if not found:
        return None
    return {**bar_start(request, found, s.bar_title, s.can_hide, HIDDEN),
            "url": reverse("stoppages") if may_open(user) else "",
            "branches": [{"name": one.place, "rows": [one]} for one in found]}


@require_GET
@require("stoppage_bar.view")
def stoppage_bar(request):
    """The bar alone. Empty when nothing is stopped."""
    response = render(request, "quality/stockouts/_bar.html", {"bar": stopped_rows(request)})
    response["Cache-Control"] = "no-store"
    return response
