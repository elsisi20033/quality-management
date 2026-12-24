"""Work shifts and where supervisors are during them.

- A supervisor (anyone with the «shift» permission, ticked per user) starts and ends a shift from the bar under the top bar; the phone's location
  is taken at both ends.
- While a shift is open, every open page sends the phone's location every LOCATION_EVERY_SECONDS (a browser can't
  do it with the app closed or the screen off, so the map shows how old each location is).
- Every saved report carries where the phone was when it was saved (taken on the phone, so a report uploaded later
  from the waiting list keeps its real place and time); it's compared with the branch's location.
- Managers see their team (the jobs under theirs in the chart) on a live map: where each one is, which branch,
  and the day's trail and branch visits.
Locations are only taken during a shift or when saving a report, and are deleted after LOCATION_KEEP_DAYS.
"""
import datetime
import math

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import alerts
from .general import current as general
from .models import Branch, LocationPing, Notification, Shift
from .permissions import allowed_branches, branch_allowed, can, descendants, managers_of, role_name, role_of

EARTH_M = 6_371_000
# from «الإعدادات العامة» (general.py): geo_accuracy_m = a fix less precise than this can't prove someone was
# outside a branch; geo_stale_min = on shift with no location for this long: the app is closed or the location is
# off; geo_same_place_m = branches this close share a building (e.g. the factory and the warehouse)


def distance_m(lat1, lng1, lat2, lng2):
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(a)))


def parse_point(data, now=None, prefix="geo_"):
    """{lat, lng, accuracy, at} from posted geo_lat / geo_lng / geo_acc / geo_at (ms since 1970, taken on the phone),
    or None when missing or not a real place. A time in the future or older than a week becomes `now`.
    `prefix` "geo_start_": where the phone was when the form was opened."""
    now = now or timezone.now()
    try:
        lat, lng = float(data.get(prefix + "lat", "")), float(data.get(prefix + "lng", ""))
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0) or math.isnan(lat + lng):
        return None
    try:
        acc = max(0.0, float(data.get(prefix + "acc", "")))
        acc = acc if math.isfinite(acc) else None   # «inf» can't be sent to the map
    except (TypeError, ValueError):
        acc = None
    try:
        at = datetime.datetime.fromtimestamp(int(float(data.get(prefix + "at", ""))) / 1000, tz=datetime.timezone.utc)
        if at > now + datetime.timedelta(minutes=2) or at < now - datetime.timedelta(days=7):
            at = now
    except (TypeError, ValueError, OverflowError, OSError):
        at = now
    return {"lat": lat, "lng": lng, "accuracy": acc, "at": min(at, now)}


def in_shift(point, since):
    """The point with the server's time when the phone says it was taken before `since`: a shift is lived now, so its
    locations can't be added to an earlier day. (A few minutes are left for a phone's clock.)"""
    if point and point["at"] < since - datetime.timedelta(minutes=5):
        point["at"] = timezone.now()
    return point


def branch_point(branch):
    if branch is None or branch.latitude is None or branch.longitude is None:
        return None
    return float(branch.latitude), float(branch.longitude)


def is_inside(distance, branch, accuracy):
    """Within the branch's radius, giving the benefit of the fix's accuracy (up to geo_accuracy_m)."""
    return distance <= branch.radius_m + min(accuracy or 0, general().geo_accuracy_m)


def nearest_branch(lat, lng, branches=None):
    """(branch, metres) of the nearest active branch that has a location, or (None, None)."""
    best = (None, None)
    for b in branches if branches is not None else Branch.objects.filter(active=True, latitude__isnull=False):
        pt = branch_point(b)
        if pt:
            d = distance_m(lat, lng, *pt)
            if best[1] is None or d < best[1]:
                best = (b, d)
    return best




def place_name(branch, branches=None):
    """The branch's name, or «أ / ب» when other active branches sit at the same place: a location there can't tell
    which of them the person is in."""
    if branch is None:
        return None
    pt = branch_point(branch)
    if pt is None:
        return branch.name
    others = branches if branches is not None else Branch.objects.filter(active=True, latitude__isnull=False)
    names = [branch.name] + [b.name for b in others if b.pk != branch.pk and branch_point(b)
                             and distance_m(*pt, *branch_point(b)) <= general().geo_same_place_m]
    return " / ".join(names)


def place_status(distance, branch, accuracy):
    """'inside' / 'outside' / 'rough' (too imprecise to tell) / 'unknown' (no location or branch has none)."""
    if distance is None or branch_point(branch) is None:
        return "unknown"
    if is_inside(distance, branch, accuracy):
        return "inside"
    if accuracy is not None and accuracy > general().geo_accuracy_m and distance <= branch.radius_m + accuracy:
        return "rough"
    return "outside"


def km(metres):
    if metres is None:
        return ""
    return f"{metres / 1000:.1f} كم" if metres >= 1000 else f"{int(round(metres))} متر"


# ---------- shifts ----------

def open_shift(user, now=None):
    """The user's open shift, or None. A shift left open longer than SHIFT_MAX_HOURS is closed here."""
    now = now or timezone.now()
    shift = Shift.objects.filter(user=user, ended_at__isnull=True).first()
    if shift and now - shift.started_at > datetime.timedelta(hours=settings.SHIFT_MAX_HOURS):
        last = shift.pings.order_by("-at").values_list("at", flat=True).first()
        shift.ended_at = max(last or shift.started_at, shift.started_at)
        shift.ended_auto = True
        shift.save(update_fields=["ended_at", "ended_auto"])
        return None
    return shift


def record(user, point, source, shift=None):
    """Store one location, with the nearest branch and whether it's inside it."""
    branch, dist = nearest_branch(point["lat"], point["lng"])
    return LocationPing.objects.create(
        user=user, shift=shift, at=point["at"], lat=point["lat"], lng=point["lng"], accuracy=point["accuracy"],
        source=source, branch=branch, distance_m=None if dist is None else int(round(dist)),
        inside=bool(branch and is_inside(dist, branch, point["accuracy"])))


_purged = {"day": None}


def purge_old(today=None):
    """Delete locations older than LOCATION_KEEP_DAYS (once a day per process)."""
    today = today or timezone.localdate()
    if _purged["day"] == today:
        return 0
    _purged["day"] = today
    cut = timezone.now() - datetime.timedelta(days=settings.LOCATION_KEEP_DAYS)
    return LocationPing.objects.filter(at__lt=cut).delete()[0]


def _back(request):
    nxt = request.POST.get("next") or "/"
    return nxt if url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure()) else "/"


def _no_location_text(request):
    return {"denied": "الموبايل رافض يدي الموقع. افتح إذن الموقع للموقع ده من إعدادات المتصفح.",
            "unavailable": "الموبايل مقدرش يحدد مكانك. شغّل الـGPS (الموقع) وجرّب تاني."}.get(
        request.POST.get("geo_error"), "مقدرناش ناخد مكانك.")


@require_POST
def shift_start(request):
    if not can(request.user, "shift"):
        raise PermissionDenied
    point = in_shift(parse_point(request.POST), timezone.now())
    if open_shift(request.user):
        messages.info(request, "إنت في شيفت بالفعل.")
        return redirect(_back(request))
    try:
        with transaction.atomic():
            shift = Shift.objects.create(user=request.user)
            if point:
                ping = record(request.user, point, "start", shift)
    except IntegrityError:   # pressed twice at the same moment
        return redirect(_back(request))
    if not point:
        messages.warning(request, "بدأت الشيفت من غير موقع. " + _no_location_text(request))
    elif ping.inside:
        messages.success(request, f"بدأت الشيفت في «{place_name(ping.branch)}». مكانك هيتبعت كل كام دقيقة طول ما البرنامج مفتوح.")
    else:
        messages.success(request, "بدأت الشيفت. مكانك هيتبعت كل كام دقيقة طول ما البرنامج مفتوح.")
    return redirect(_back(request))


@require_POST
def shift_end(request):
    shift = open_shift(request.user)
    if not shift:
        messages.info(request, "مفيش شيفت مفتوح.")
        return redirect(_back(request))
    point = in_shift(parse_point(request.POST), shift.started_at)
    with transaction.atomic():
        if point:
            record(request.user, point, "end", shift)
        shift.ended_at = timezone.now()
        shift.save(update_fields=["ended_at"])
    hours = (shift.ended_at - shift.started_at).total_seconds() / 3600
    messages.success(request, f"خلصت الشيفت ({int(hours)} ساعة و{int(hours * 60) % 60} دقيقة). شكراً!")
    return redirect(_back(request))


@require_POST
def ping(request):
    """The phone's location while a shift is open → where that is (nearest branch).
    409 = no open shift (the page should stop sending)."""
    shift = open_shift(request.user)
    if not shift:
        return HttpResponse(status=409)
    point = in_shift(parse_point(request.POST), shift.started_at)
    if not point:
        return HttpResponse(status=400)
    last = shift.pings.order_by("-at").first()
    if last is None or (point["at"] - last.at).total_seconds() >= 45:   # several open tabs send once
        last = record(request.user, point, "beat", shift)
    purge_old()
    return JsonResponse({"branch": place_name(last.branch), "inside": last.inside,
                         "dist": km(last.distance_m)})


GEO_ERRORS = ("denied", "unavailable", "timeout", "unsupported")


def _distance_to(branch, point):
    target = branch_point(branch)
    return None if target is None else int(round(distance_m(point["lat"], point["lng"], *target)))


def on_report_saved(request, evaluation, created):
    """Called when a report is saved: keep where the phone was when the form was opened (the first time) and when
    it was saved, and tell the supervisor's manager(s) when a new report was saved clearly away from its branch."""
    start = parse_point(request.POST, prefix="geo_start_")
    if start and created:   # a later edit is opened after the visit: its place and time say nothing about the start
        evaluation.start_lat, evaluation.start_lng = start["lat"], start["lng"]
        evaluation.start_accuracy, evaluation.start_at = start["accuracy"], start["at"]
        evaluation.start_distance_m = _distance_to(evaluation.branch, start)
        evaluation.save(update_fields=["start_lat", "start_lng", "start_accuracy", "start_at", "start_distance_m"])
    point = parse_point(request.POST)
    if not point:
        why = request.POST.get("geo_error", "")
        why = why if why in GEO_ERRORS else "unavailable"
        if evaluation.geo_lat is None and evaluation.geo_error != why:
            evaluation.geo_error = why
            evaluation.save(update_fields=["geo_error"])
        return
    shift = open_shift(request.user, now=point["at"]) if point["at"] > timezone.now() - datetime.timedelta(hours=1) else None
    record(request.user, point, "evaluation", shift)
    dist = _distance_to(evaluation.branch, point)
    was = place_status(evaluation.geo_distance_m, evaluation.branch, evaluation.geo_accuracy)
    evaluation.geo_lat, evaluation.geo_lng = point["lat"], point["lng"]
    evaluation.geo_accuracy, evaluation.geo_at, evaluation.geo_distance_m = point["accuracy"], point["at"], dist
    evaluation.geo_error = ""
    evaluation.save(update_fields=["geo_lat", "geo_lng", "geo_accuracy", "geo_at", "geo_distance_m", "geo_error"])
    now = place_status(dist, evaluation.branch, point["accuracy"])
    if now == "outside" and (created or was != "outside"):
        who = request.user.get_full_name() or request.user.first_name or request.user.username
        what = evaluation.what
        text = alerts.text("reports.far", الاسم=who, التقرير=what, الفرع=evaluation.branch.name, المسافة=km(dist))
        if text:
            url = reverse("detail", args=[evaluation.pk])
            Notification.objects.bulk_create([Notification(user=u, text=text[:300], url=url)
                                              for u in far_watchers(request.user, evaluation.branch)])


def far_watchers(user, branch):
    """Who gets «تقرير اتحفظ بعيد عن الفرع», as chosen in its settings (each once, never the author)."""
    out = {}
    codes = alerts.who("reports.far")
    if "managers" in codes:
        out.update((u.pk, u) for u in place_watchers(user, branch))
    if "geo_all" in codes:
        people = get_user_model().objects.filter(is_active=True, profile__isnull=False).select_related("profile")
        out.update((u.pk, u) for u in people if can(u, "geo.view") and branch_allowed(u, branch))
    out.update((u.pk, u) for u in alerts.job_people(codes, branch) if can(u, "geo.view"))
    out.pop(user.pk, None)
    return list(out.values())


def place_watchers(user, branch):
    """Who is told that a report was saved away from its branch: the author's manager(s) in the chart who may see
    where reports are saved; when none of them may, everyone active who may and sees the branch (system admin / quality manager)."""
    managers = [u for u in managers_of(user) if can(u, "geo.view")]
    if managers:
        return managers
    people = get_user_model().objects.filter(is_active=True, profile__isnull=False).exclude(pk=user.pk).select_related("profile")
    return [u for u in people if can(u, "geo.view") and branch_allowed(u, branch)]


NO_GEO_WHY = {"denied": "إذن الموقع مقفول على الموبايل", "unavailable": "الـGPS مقفول أو مفيش إشارة",
              "timeout": "الموبايل اتأخر في تحديد المكان", "unsupported": "المتصفح مش بيدي الموقع"}


def _place(distance, branch, accuracy, verb):
    status = place_status(distance, branch, accuracy)
    if status == "unknown":
        return {"status": "unknown", "text": f"{verb} بموقع، بس الفرع ملوش موقع متسجل للمقارنة"}
    if status == "inside":
        return {"status": "inside", "text": f"{verb} وهو في الفرع"}
    if status == "rough":
        return {"status": "rough", "text": f"{verb} بموقع مش دقيق (± {km(accuracy)})"}
    return {"status": "outside", "text": f"{verb} على بعد {km(distance)} من الفرع"}


def evaluation_place(evaluation):
    """For the report page: {'status', 'text'} about where it was saved, plus `start` (where the form was opened)
    and `minutes` between the two when both are known."""
    if evaluation.geo_lat is None:
        why = NO_GEO_WHY.get(evaluation.geo_error)
        out = {"status": "none", "text": "اتحفظ من غير موقع" + (f" ({why})" if why else "")}
    else:
        out = _place(evaluation.geo_distance_m, evaluation.branch, evaluation.geo_accuracy, "اتحفظ")
        out["at"] = evaluation.geo_at
    if evaluation.start_lat is not None:
        out["start"] = _place(evaluation.start_distance_m, evaluation.branch, evaluation.start_accuracy, "اتفتح")
        out["start"]["at"] = evaluation.start_at
        if evaluation.geo_at and evaluation.start_at and evaluation.geo_at >= evaluation.start_at:
            out["minutes"] = int((evaluation.geo_at - evaluation.start_at).total_seconds() // 60)
    return out


def context(request):
    """For the shift bar on every page."""
    user = getattr(request, "user", None)   # empty on an address refused before the sign-in is read (404 page)
    if not user or not user.is_authenticated or not can(user, "shift"):
        return {}
    return {"shift": open_shift(user), "can_shift": True, "ping_seconds": settings.LOCATION_EVERY_SECONDS}


# ---------- the live map ----------

def team_users(viewer):
    """Active people in the jobs under the viewer's job in the chart."""
    below = descendants(role_of(viewer))
    return list(get_user_model().objects.filter(is_active=True, profile__role__in=below).exclude(pk=viewer.pk)
                .select_related("profile").order_by("first_name", "username"))


def visits(pings, names=None):
    """Consecutive locations inside the same branch → [{branch, from, to}] (names: branch id → place name)."""
    names = names or {}
    out = []
    for p in pings:
        if not p.inside or p.branch_id is None:
            continue
        if out and out[-1]["id"] == p.branch_id and (p.at - out[-1]["_to"]).total_seconds() < 45 * 60:
            out[-1]["_to"] = p.at
        else:
            out.append({"id": p.branch_id, "branch": names.get(p.branch_id, p.branch.name), "_from": p.at, "_to": p.at})
    return out


def _hm(dt):
    return timezone.localtime(dt).strftime("%H:%M")


def live_map(request):
    from .permissions import sees_team_map
    if not sees_team_map(request.user) or not descendants(role_of(request.user) or ""):
        raise PermissionDenied
    return render(request, "quality/live_map.html", {
        "today": timezone.localdate().isoformat(), "stale_minutes": general().geo_stale_min})


def live_data(request):
    from .permissions import sees_team_map
    if not sees_team_map(request.user) or not descendants(role_of(request.user) or ""):
        raise PermissionDenied
    try:
        day = datetime.date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        day = timezone.localdate()
    now = timezone.now()
    people = team_users(request.user)
    rows = day_rows(people, day, now)
    branches = [{"id": b.pk, "name": b.name, "lat": float(b.latitude), "lng": float(b.longitude), "r": b.radius_m}
                for b in allowed_branches(request.user, Branch.objects.filter(active=True, latitude__isnull=False))]
    return JsonResponse({
        "day": day.isoformat(), "live": day == timezone.localdate(), "now": _hm(now),
        "people": rows, "branches": branches, "team": len(people),
        "no_location": Branch.objects.filter(active=True, latitude__isnull=True).count(),
    })


def day_rows(people, day, now=None):
    """One row per person who had a shift or a location on `day`: shifts, last location, trail, branch visits
    (the team map; the API and MCP give the same without the trail)."""
    from .presence import is_online
    now = now or timezone.now()
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.datetime.combine(day, datetime.time.min), tz)
    end = start + datetime.timedelta(days=1)
    ids = [u.pk for u in people]
    located = list(Branch.objects.filter(active=True, latitude__isnull=False))
    names = {b.pk: place_name(b, located) for b in located}
    for u in people:   # close shifts left open too long before showing them
        open_shift(u, now)
    shifts = {}
    for s in Shift.objects.filter(user_id__in=ids, started_at__lt=end).exclude(ended_at__lt=start).order_by("started_at"):
        shifts.setdefault(s.user_id, []).append(s)
    pings = {}
    for p in (LocationPing.objects.filter(user_id__in=ids, at__gte=start, at__lt=end)
              .select_related("branch").order_by("at", "id")):
        pings.setdefault(p.user_id, []).append(p)
    rows = []
    for u in people:
        mine, trail = shifts.get(u.pk, []), pings.get(u.pk, [])
        if not mine and not trail:
            continue
        current = next((s for s in mine if s.ended_at is None), None)
        last = trail[-1] if trail else None
        age = (now - last.at).total_seconds() / 60 if last else None
        rows.append({
            "id": u.pk, "name": u.get_full_name() or u.first_name or u.username, "role": role_name(u.profile.role),
            "online": is_online(u.profile, now), "activity": u.profile.activity if is_online(u.profile, now) else "",
            "on_shift": current is not None,
            "stale": current is not None and (age is None or age > general().geo_stale_min),
            "shifts": [{"from": _hm(s.started_at), "to": _hm(s.ended_at) if s.ended_at else None, "auto": s.ended_auto}
                       for s in mine],
            "last": None if not last else {
                "lat": last.lat, "lng": last.lng, "acc": last.accuracy, "at": _hm(last.at),
                "ago": int(age), "branch": (names.get(last.branch_id) or last.branch.name) if last.branch_id else None, "inside": last.inside,
                "dist": km(last.distance_m)},
            "trail": [[p.lat, p.lng] for p in trail],
            "points": [{"lat": p.lat, "lng": p.lng, "at": _hm(p.at), "source": p.get_source_display(),
                        "kind": p.source} for p in trail if p.source != "beat"],
            "visits": [{"branch": v["branch"], "from": _hm(v["_from"]), "to": _hm(v["_to"])} for v in visits(trail, names)],
        })
    rows.sort(key=lambda r: (not r["on_shift"], r["stale"], r["name"]))
    return rows
