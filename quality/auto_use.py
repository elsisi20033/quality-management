"""«الحماية من الفتح الآلي»: does an account open pages the way a program does, and what happens then.

- Too fast (many pages in a few seconds, or the same page again and again): the person waits a little, then goes
  on by themselves. The account isn't stopped: a person clicking quickly can reach these limits.
- Like a clock (visits the same time apart for hours): the account is stopped until a system admin turns it on.

The limits and the length of the wait are in SecuritySettings (page «الحماية وسجل الدخول»). Called for every page
by SecurityGuard (security.py).
"""
import datetime
import statistics

from django.contrib.auth import get_user_model
from django.shortcuts import render
from django.core.cache import cache
from django.utils import timezone

from . import geo
from .models import LoginEvent, PageHit

# no page view: files, background calls, the machine-to-machine doors
NOT_PAGES = ("/static/", "/media/", "/sw.js", "/presence/", "/favicon", "/manifest", "/brand/", "/api/", "/mcp", "/oauth/",
             "/.well-known/", "/shift/", "/team/map/data/", "/push/", "/notifications/count")
# pages that reload themselves while they wait for something («تقاريري» while a report is being made)
RELOADS_ITSELF = ("/exports/",)


def is_page(request):
    """Is this request a page the person opened (not a file or a background call)?"""
    if request.method != "GET" or request.path.startswith(NOT_PAGES) or request.path in RELOADS_ITSELF:
        return False
    if request.headers.get("X-Requested-With"):
        return False
    if "prefetch" in (request.headers.get("Sec-Purpose", "") + request.headers.get("Purpose", "")).lower():
        return False   # the browser loading a link ahead of a click
    if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
        return False   # opened by another site (a link or a popup there): not this person's own browsing
    dest = request.headers.get("Sec-Fetch-Dest")
    if dest == "empty" and request.headers.get("Sec-Fetch-Mode") == "navigate":
        return True    # a page the service worker (sw.js) passes on: it arrives as "empty", but it's still a page
    return dest in (None, "document", "iframe")   # programs that send no Sec-Fetch header count too


def hidden_pages(request, response, user):
    """Too many whole pages in a minute by requests that say they aren't the person's own browsing (is_page is False
    because of their headers)? A program can send any header, so these have a limit of their own, far above what the
    app's own scripts ask for (SecuritySettings.hidden_pages_min)."""
    if (request.method != "GET" or request.path.startswith(NOT_PAGES) or response.status_code != 200 or response.streaming
            or not response.content[:40].lstrip().lower().startswith(b"<!doctype html")):
        return False
    key = f"hidden-pages:{user.pk}:{timezone.now():%Y%m%d%H%M}"
    cache.add(key, 0, 120)
    count, most = cache.incr(key), security.current().hidden_pages_min
    if count == most + 1:   # once a minute, not at every request
        start_wait(user, f"أكتر من {most} صفحة في الدقيقة من ورا المتصفح", request)
    return count > most


# ── too fast: a short wait ──────────────────────────────────────────────────────────────────────────────────────

def _last_event(user, kind):
    """When this account last had a LoginEvent of this kind, or None."""
    return LoginEvent.objects.filter(user=user, kind=kind).order_by("-at").values_list("at", flat=True).first()


def too_fast(user, now=None):
    """Why the page just opened is one too many, or "". Pages before the last wait don't count again."""
    now = now or timezone.now()
    s = security.current()
    longest = max(s.burst_seconds, s.burst2_seconds, s.same_page_seconds)
    hits = PageHit.objects.filter(user=user, at__gte=now - datetime.timedelta(seconds=longest), at__lte=now)
    waited = _last_event(user, "wait")
    if waited:
        hits = hits.filter(at__gt=waited)
    hits = list(hits.order_by("at").values_list("at", "path"))
    if not hits:
        return ""

    def reached(times, count, seconds):
        """Were the last `count` pages opened within `seconds`?"""
        return len(times) >= count and (times[-1] - times[-count]).total_seconds() <= seconds

    times = [at for at, _ in hits]
    for count, seconds in ((s.burst_pages, s.burst_seconds), (s.burst2_pages, s.burst2_seconds)):
        if reached(times, count, seconds):
            return f"فتح {count} {'صفحات' if count <= 10 else 'صفحة'} في {seconds} ثانية"
    path = hits[-1][1]
    count, seconds = s.same_page_count, s.same_page_seconds
    if reached([at for at, p in hits if p == path], count, seconds):
        return f"فتح نفس الصفحة {count} {'مرات' if count <= 10 else 'مرة'} في {seconds} ثانية ({path})"
    return ""


def seconds_left(user):
    """How many seconds this account still has to wait (0 = it may go on)."""
    started = _last_event(user, "wait")
    if not started:
        return 0
    passed = (timezone.now() - started).total_seconds()
    return max(0, round(security.current().slow_wait_seconds - passed))


def start_wait(user, reason, request):
    """Keep the wait in «سجل الدخول» and tell the admins, once a day for each account."""
    today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    told_today = LoginEvent.objects.filter(user=user, kind="wait", at__gte=today).exists()
    security._event("wait", request, user, note=reason[:300])
    if not told_today:
        security._alert("security.waiting", الاسم=security._name(user), السبب=reason)


def wait_page(request, seconds):
    """«استنى شوية»: the browser opens the same address again by itself when the wait is over."""
    response = render(request, "quality/slow_down.html", {"seconds": seconds}, status=429)
    response["Refresh"] = str(seconds + 1)
    response["Retry-After"] = str(seconds + 1)
    response["Cache-Control"] = "no-store"
    return response


# ── like a clock: the account stops ─────────────────────────────────────────────────────────────────────────────

def looks_automatic(user, now=None):
    """Why this account's visits look like a program running on a timer, or "".
    Pages from before the last stop don't count, or an account turned on again would stop at its first page."""
    now = now or timezone.now()
    since = now - datetime.timedelta(hours=8)
    stopped = _last_event(user, "bot")
    if stopped:
        since = max(since, stopped)
    times = list(PageHit.objects.filter(user=user, at__gt=since).order_by("at").values_list("at", flat=True))
    if not times:
        return ""
    s = security.current()
    starts = [times[0]] + [b for a, b in zip(times, times[1:]) if (b - a).total_seconds() >= s.idle_gap]
    visits = s.periodic_visits
    gaps = [(b - a).total_seconds() for a, b in zip(starts, starts[1:])][-(visits - 1):]
    if len(gaps) == visits - 1 and all(s.periodic_min * 60 <= g <= s.periodic_max * 60 for g in gaps):
        mid = statistics.median(gaps)
        slack = max(s.periodic_slack, mid * s.periodic_slack_pct / 100)
        if all(abs(g - mid) <= slack for g in gaps):
            return f"بيفتح البرنامج كل {round(mid / 60)} دقيقة بالظبط ({visits} مرات ورا بعض)"
    return ""


def stop(user, reason, request=None):
    """Stop the account (it can't log in until a system admin turns it on again) and tell the admins."""
    User = get_user_model()
    User.objects.filter(pk=user.pk).update(is_active=False)
    from .accounts import close_account
    close_account(user)
    from . import audit
    audit.note("users", "مستخدم", user.username, f"اتوقف تلقائي: {reason}")
    security._event("bot", request, user, note=reason[:300])
    ip = security.client_ip(request) if request else ""
    security._alert("security.stopped", الاسم=security._name(user), السبب=reason,
                    المكان=f" — من {ip} {geo.label(ip)}".rstrip() if ip else "")


# imported last: security.py imports this file
from . import security  # noqa: E402
