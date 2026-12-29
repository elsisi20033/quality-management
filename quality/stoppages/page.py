"""The page «توقف العمل»: writing that a place stopped, what is stopped now with «رجع يشتغل», and the log of a period with
how long each place was stopped and each reason took."""
import datetime

from django.shortcuts import render
from django.utils import timezone

from ..dates import day_of
from ..models import StoppageReason, StoppageSettings
from ..permissions import require
from ..stockouts.summary import add_up
from .common import CENTRE, open_now, places, visible
from .form import StoppageForm

MOST_ROWS = 200   # rows shown in the log; the totals count them all
NO_REASON = "من غير سبب"


def _day_start(day):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))


def log_filter(user, start, end, place="", reason=""):
    """The stoppages that started from `start` to `end` (days), of this place and for this reason when chosen."""
    found = visible(user).filter(started_at__gte=_day_start(start),
                                 started_at__lt=_day_start(end + datetime.timedelta(days=1)))
    if place == CENTRE:
        found = found.filter(branch=None)
    elif str(place).isdecimal():
        found = found.filter(branch_id=place)
    if str(reason).isdecimal():
        found = found.filter(reason_id=reason)
    return found


def totals(stoppages, now):
    """How many times and how long: of each place, and for each reason. What is still stopped counts until `now`."""
    return {"places": add_up(stoppages, lambda one: one.place, now),
            "reasons": add_up(stoppages, lambda one: one.reason_name or NO_REASON, now),
            "seconds": sum(one.seconds(now) for one in stoppages)}


@require("stoppage.view", "stoppage_centre.view")
def stoppages_page(request):
    return show_page(request)


def show_page(request, form=None):
    """`form`: the one just sent, when something in it is wrong."""
    s, now, user = StoppageSettings.current(), timezone.now(), request.user
    if form is None and s.enabled and places(user, s.centre_name, "edit"):
        form = StoppageForm(user=user, settings=s)
    end = day_of(request.GET.get("to")) or timezone.localdate()
    start = day_of(request.GET.get("from")) or end - datetime.timedelta(days=s.page_days - 1)
    if start > end:
        start, end = end, start
    chosen = {key: request.GET.get(key, "") for key in ("place", "reason")}
    log = list(log_filter(user, start, end, **chosen).select_related("created_by", "ended_by"))
    found = totals(log, now)
    return render(request, "quality/stoppages/page.html", {
        "s": s, "now": now, "form": form, "open": open_now(user).select_related("created_by"),
        "log": log[:MOST_ROWS], "more": max(0, len(log) - MOST_ROWS), "count": len(log), "seconds": found["seconds"],
        "totals_shown": [("المدة لكل مكان", found["places"]), ("المدة لكل سبب", found["reasons"])],
        "start": start, "end": end, "chosen": chosen, "places": places(user, s.centre_name),
        "reasons": StoppageReason.objects.all(),
    })
