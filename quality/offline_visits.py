"""Opening a visit's page, or a corrective action to write, with no connection: which ones the phone keeps, and the page that
lists them there.

The phone does the keeping: static/quality/sw-visits.js and sw-capa.js (the service worker) copy the pages, and
offline-visits.js runs in the pages. How many and how often they are renewed: «الإعدادات العامة» (offline_visits, offline_capa,
offline_hours). What is written in a corrective action there is kept and uploaded by capa-offline.js.
A copy is an ordinary page asked for with the header X-Offline-Copy: 1 (see `is_copy`)."""
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from . import causes, workflow
from .general import current as general
from .general import grade
from .models import Evaluation

OPENED_MOST = 50   # at most this many «opened on this phone» numbers are read from the address


def is_copy(request):
    """The service worker is asking for a copy to keep on the phone (nobody is looking at the page now)."""
    return request.headers.get("X-Offline-Copy") == "1"


def visit_info(user, e):
    """What the list of kept visits says about visit `e`."""
    percent = e.totals()[2]
    return {
        "id": e.pk, "url": reverse("detail", args=[e.pk]), "branch": e.branch.name, "date": e.date.isoformat(),
        "what": "" if e.kind == "quality" else e.what, "night": e.night, "percent": str(percent),
        "grade": grade(percent), "status": e.status, "status_label": e.status_label,
        "to_verify": causes.verify_context(user, e)["verify_left"],
    }


def visits_to_keep(user, opened=()):
    """The visits to keep on this person's phone, up to the number in the settings: first the ones they opened on it
    (`opened`: their numbers), then the ones they did themselves, then the newest others they may open."""
    most = general().offline_visits
    mine = workflow.scope_for(user, Evaluation.objects.select_related("branch", "created_by"))
    newest = mine.order_by("-date", "-pk")
    chosen = {}
    for group in (newest.filter(pk__in=opened), newest.filter(created_by=user), newest):
        for e in group[:most]:
            if len(chosen) < most:
                chosen.setdefault(e.pk, e)
    return list(chosen.values())


def capa_info(e):
    """What the phone says about the corrective action of visit `e`: in its list, and when it uploads what was written.
    `stage`: when its stage started; a copy from another stage (before it was returned, say) is made again (sw-capa.js)."""
    return {"id": e.pk, "url": reverse("capa", args=[e.pk]), "branch": e.branch.name, "date": e.date.isoformat(),
            "what": "" if e.kind == "quality" else e.what, "stage": e.stage_at.isoformat() if e.stage_at else ""}


@require_GET
def offline_visits(request):
    """The list the service worker asks for (JSON). `opened`: numbers of visits opened on this phone, «5,9»."""
    opened = [int(n) for n in request.GET.get("opened", "").split(",")[:OPENED_MOST] if n.isascii() and n.isdigit()
              and len(n) < 12]
    return JsonResponse({"visits": [visit_info(request.user, e) for e in visits_to_keep(request.user, opened)]})


@require_GET
def offline_capa(request):
    """The corrective actions this person has to write now, the most urgent first, up to the number in the settings: the
    service worker (sw-capa.js) keeps their pages."""
    rows = workflow.capa_todo(request.user)[:general().offline_capa]
    return JsonResponse({"pages": [capa_info(row["e"]) for row in rows]})


@require_GET
def offline_page(request):
    """«محفوظ على الموبايل»: the phone keeps this page and shows it in place of any page it can't open with no connection;
    offline-visits.js fills in the lists from what is kept on the phone."""
    return render(request, "quality/offline.html")
