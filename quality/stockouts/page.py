"""The page «لاست المنتجات»: saying that a product ran out, what is out now with «اتوفر», and the log of a period with
how long each product was out. Writing one that is over already is in past.py."""
import datetime

from django.shortcuts import render
from django.utils import timezone

from ..dates import day_of
from ..models import Branch, MenuProduct
from ..permissions import allowed_branches, can, require
from .common import form_branches, open_now, settings, visible
from .ending import CHOICES, SPAN, end_due
from .products import grouped
from .summary import totals

MOST_ROWS = 200   # rows shown in the log; the totals count them all


def _day_start(day):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))


def log_filter(user, start, end, branch="", product=""):
    """The stockouts that started from `start` to `end` (days), in this branch and of this product when chosen."""
    outs = visible(user).filter(started_at__gte=_day_start(start),
                                started_at__lt=_day_start(end + datetime.timedelta(days=1)))
    if str(branch).isdecimal():
        outs = outs.filter(branch_id=branch)
    if str(product).isdecimal():
        outs = outs.filter(product_id=product)
    return outs


@require("stockout.view")
def stockouts_page(request):
    return show_page(request)


def show_page(request, past=None):
    """`past`: the form of past.py just sent, when something in it is wrong."""
    s, now, user = settings(), timezone.now(), request.user
    end_due(now)
    today = timezone.localdate()
    end = day_of(request.GET.get("to")) or today
    start = day_of(request.GET.get("from")) or end - datetime.timedelta(days=s.page_days - 1)
    if start > end:
        start, end = end, start
    chosen = {key: request.GET.get(key, "") for key in ("branch", "product")}
    log = list(log_filter(user, start, end, **chosen).select_related("reported_by", "ended_by"))
    products = list(MenuProduct.objects.all())
    found = totals(log, now)
    reports = s.enabled and can(user, "stockout.edit")
    form_products = grouped(p for p in products if p.active) if reports else []
    places = form_branches(user) if reports else []
    if past is None and form_products and places:
        past = PastForm(user=user)
    return render(request, "quality/stockouts/page.html", {
        "s": s, "now": now, "open": open_now(user).select_related("reported_by"),
        "reports": reports, "form_branches": places, "form_products": form_products,
        "past": past, "past_times": [past["started_at"], past["ended_at"]] if past else [],
        "end_choices": [choice for choice in CHOICES if choice[0] != SPAN or s.span_minutes],
        "spans": [(minutes, minutes * 60) for minutes in s.span_minutes],
        "log": log[:MOST_ROWS], "more": max(0, len(log) - MOST_ROWS), "count": len(log),
        "totals_shown": [("المدة لكل منتج", found["products"]), ("المدة لكل فرع", found["branches"])],
        "start": start, "end": end, "chosen": chosen, "products": grouped(products),
        "branches": allowed_branches(user, Branch.objects.filter(active=True, type="sales")),
    })


# imported last: past.py needs show_page from here
from .past import PastForm  # noqa: E402
