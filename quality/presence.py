"""Who is in the app right now, and what they are doing.

Every page a user opens (and a heartbeat sent once a minute by an open, visible page: live.js) stores the time and a
short description of the page on their profile. Someone seen in the last «online_minutes» of «الإعدادات العامة» is shown as online;
logging out clears it.
"""
import datetime
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver
from django.http import HttpResponse, JsonResponse
from django.urls import Resolver404, resolve
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import live
from .general import current as general
from .offline_visits import is_copy
from .page_memo import one_page
from .presence_labels import ACTIONS, PAGES, UNKNOWN   # the text for each page (every page is listed there)

SAVE_EVERY = datetime.timedelta(seconds=30)
SKIP = ("/static/", "/media/", "/sw.js", "/api/", "/mcp", "/oauth/", "/.well-known/", "/login/", "/logout/",
        "/presence/", "/admin/", "/favicon", "/manifest", "/brand/", "/shift/", "/team/map/data/")


def describe(path, params, user):
    """Short Arabic text for the page at `path` (with its query/form `params`). Names only what `user` may see:
    the heartbeat's page comes from the browser, so it can't be trusted to be a page they really opened."""
    from .models import Evaluation
    from .permissions import allowed_branches, can, scope_reports
    try:
        match = resolve(path)
    except Resolver404:
        return ""
    name = match.url_name
    if name == "entry":
        branch = allowed_branches(user).filter(pk=params.get("branch") or 0).first() if str(params.get("branch", "")).isdigit() else None
        if params.get("report") == "visit":
            return f"بيسجّل زيارة «{branch.name}»" if branch else "بيبدأ زيارة فرع"
        if params.get("report") == "maintenance":
            return f"بيعمل تقرير صيانة «{branch.name}»" if branch else "بيبدأ تقرير صيانة"
        from .models import report_types
        other = report_types().get(params.get("report") or "quality")
        if other and other.key != "quality":
            return f"بيعمل {other.name} «{branch.name}»" if branch else f"بيبدأ {other.name}"
        return f"بيقيّم «{branch.name}»" if branch else "بيبدأ تقييم جديد"
    if name == "detail":
        manager = Evaluation.all_objects if can(user, "trash.view") else Evaluation.objects   # as evaluation_detail
        e = scope_reports(user, manager.select_related("branch")).filter(pk=match.kwargs.get("pk")).first()
        what = e.what if e else "تقييم"
        return f"بيشوف {what} «{e.branch.name}» ⁦{e.date:%Y‑%m‑%d}⁩" if e else "بيشوف تقييم"
    if name == "complaint_detail":
        from .complaints.common import scoped   # only a complaint this person may open names its branch
        c = scoped(user).filter(pk=match.kwargs.get("pk")).first()
        return f"بيشوف شكوى «{c.branch.name}»" if c else PAGES[name]
    if name in ACTIONS:
        return ""   # a button: the page it sends them back to sets the text
    return PAGES.get(name, UNKNOWN)


def save(user, text, now=None):
    from .models import Profile
    now = now or timezone.now()
    profile = getattr(user, "profile", None)
    if profile is None:
        return
    if profile.last_seen and now - profile.last_seen < SAVE_EVERY and profile.activity == text:
        return
    Profile.objects.filter(pk=profile.pk).update(last_seen=now, last_opened=now, activity=text[:150])
    profile.last_seen, profile.activity = now, text[:150]


class PresenceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if (user is not None and user.is_authenticated and response.status_code < 400
                and not request.path.startswith(SKIP) and request.GET.get("blank") != "1" and not is_copy(request)
                and not live.is_ahead(request)):
            params = request.POST if request.method == "POST" else request.GET
            text = describe(request.path, params, user)
            if request.headers.get("X-Entry-Sync") == "1" and text.startswith("بيقيّم"):
                text = text.replace("بيقيّم", "بيرفع تقييم", 1)
            if text:
                save(user, text)
            from . import clock
            clock.from_a_page()
        return response


@require_POST
def heartbeat(request):
    """Sent by an open page once a minute while it's visible: the user is still here, on that page. The answer is what
    changed since: the bell's number and the lists the page shows (live/numbers.py), while «البرنامج يتحدّث لوحده» is on."""
    url = urlsplit(request.POST.get("page", ""))
    params = {k: v[0] for k, v in parse_qs(url.query).items()}
    text = describe(url.path or "/", params, request.user)
    if text:
        save(request.user, text)
    if not general().easy_live:
        return HttpResponse(status=204)
    with one_page():
        return JsonResponse(live.answer(request.user, request.POST.getlist("list")))


@receiver(user_logged_out)
def _logged_out(sender, request, user, **kwargs):
    from .models import Profile
    if user is not None:
        Profile.objects.filter(user=user).update(last_seen=None, activity="")


def is_online(profile, now=None):
    now = now or timezone.now()
    return bool(profile and profile.last_seen and now - profile.last_seen < datetime.timedelta(minutes=general().online_minutes))
