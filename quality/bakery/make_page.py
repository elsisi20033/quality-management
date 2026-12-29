"""What is needed for every coming order, by branch and bread, and the orders of any earlier day. The bakery sees the
orders it makes, the store the ones it sends, and somebody of a branch all the orders of their own branches."""
from django.shortcuts import render
from django.utils import timezone

from ..dates import day_of
from ..permissions import require
from .closing import close_due
from .common import bread_branches, fills, may_see, seen_branches, settings
from .sheet import sheet
from .slots import coming, slots_of_days


def sheet_for(user, day=None, now=None):
    """The orders this person sees: of `day`, or the coming ones. For a day, only the ones with something in them."""
    now = now or timezone.now()
    slots = [slot for slot in (slots_of_days([day]) if day else coming(now)) if may_see(user, slot)]
    if not settings().enabled:
        slots = [slot for slot in slots if slot.closed]
    everyone = seen_branches(user)
    # an open order is about the branches that get bread now, a closed one about the ones that were in it
    opened = sheet([s for s in slots if not s.closed], everyone.filter(pk__in=bread_branches()))
    closed = sheet([s for s in slots if s.closed], everyone)
    found = sorted(opened + closed, key=lambda one: one["slot"].deliver_at)
    # a day gone by has no open orders: one never closed was never made
    return [{**one, "open": one["slot"].open(now), "pdf": one["slot"].closed and fills(user, one["slot"].to_store)}
            for one in found
            if not day or one["any"] and (one["slot"].closed or now < one["slot"].deliver_at)]


def page_title(user):
    """Named after what this person makes ready."""
    makes, sends = fills(user, False), fills(user, True)
    if makes and sends:
        return "المطلوب من الفرن والمخزن"
    return "المطلوب من الفرن" if makes else "المطلوب من المخزن" if sends else "كل الأوردرات"


@require("bread_make.view", "bread_store.view", "bread_order.view")
def make_page(request):
    close_due()
    day = day_of(request.GET.get("day"))
    return render(request, "quality/bakery/make.html", {
        "s": settings(), "day": day, "orders": sheet_for(request.user, day), "today": timezone.localdate(),
        "title": page_title(request.user), "make_title": page_title(request.user)})
