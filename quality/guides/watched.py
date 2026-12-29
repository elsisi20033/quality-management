"""«مين اتفرج»: everyone whose job has a video, whether they watched it, and a reminder to the ones who didn't."""
import datetime

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import alerts
from ..models import GuideSettings, GuideVideo, GuideView, Notification
from ..permissions import require, role_of
from .common import job_choices


def length_text(seconds):
    """99 → «1:39»."""
    return f"{seconds // 60}:{seconds % 60:02d}"


def people():
    """One row per working account whose job has a video: {"user", "job", "video", "view"} (view None: never opened)."""
    video_of = {}   # job → its video, the first in order
    for video in GuideVideo.objects.filter(active=True, for_job=True):
        for code in video.jobs:
            video_of.setdefault(code, video)
    views = {(v.user_id, v.video_id): v for v in GuideView.objects.filter(video__in=set(video_of.values()))}
    names = dict(job_choices())
    users = get_user_model().objects.filter(is_active=True).select_related("profile").prefetch_related("profile__branches")
    rows = []
    for user in users.order_by("first_name", "username"):
        video = video_of.get(role_of(user))
        if video:
            rows.append({"user": user, "job": names.get(role_of(user), ""), "video": video,
                         "view": views.get((user.pk, video.pk))})
    return rows


def _done(row):
    return bool(row["view"] and row["view"].done_at)


def _to_remind(rows):
    """Those who didn't finish, without whoever was reminded a short while ago (`remind_days`)."""
    since = timezone.now() - datetime.timedelta(days=GuideSettings.get().remind_days)
    return [r for r in rows if not _done(r)
            and not (r["view"] and r["view"].reminded_at and r["view"].reminded_at > since)]


@require("guide_settings.edit")
def guide_watched(request):
    rows = people()
    jobs = {}
    for r in rows:
        job = jobs.setdefault(r["job"], {"name": r["job"], "done": 0, "all": 0})
        job["all"] += 1
        job["done"] += _done(r)
    for job in jobs.values():
        job["percent"] = job["done"] * 100 // job["all"]
    late = [r for r in rows if not _done(r)]
    started = sum(1 for r in late if r["view"] and r["view"].at)
    return render(request, "quality/guides/watched.html", {
        "rows": rows, "jobs": jobs.values(), "late": late, "done": len(rows) - len(late), "started": started,
        "never": len(late) - started, "to_remind": len(_to_remind(rows))})


@require("guide_settings.edit")
@require_POST
@transaction.atomic
def guide_remind(request):
    GuideSettings.objects.select_for_update().get(pk=GuideSettings.get().pk)   # two presses together: one reminder each
    rows, now = _to_remind(people()), timezone.now()
    notes = []
    for r in rows:
        text = alerts.text("guides.remind", الفيديو=r["video"].title,
                           المدة=f"\u2066{length_text(r['video'].seconds)}\u2069")
        if text:
            notes.append(Notification(user=r["user"], text=text[:300], url=reverse("guides"), kind="guides"))
    if not notes:
        messages.error(request, "مفيش تذكير اتبعت: التنبيه مقفول، أو كلهم اتبعتلهم قريب." if people() else "مفيش حد ليه فيديو.")
        return redirect("guide_watched")
    GuideView.objects.bulk_create([GuideView(video=r["video"], user=r["user"]) for r in rows if not r["view"]],
                                  ignore_conflicts=True)
    for video in {r["video"] for r in rows}:
        GuideView.objects.filter(video=video, user__in=[r["user"] for r in rows if r["video"] == video]).update(
            reminded_at=now)
    Notification.objects.bulk_create(notes)
    messages.success(request, f"التذكير اتبعت لـ\u2068{len(notes)}\u2069.")
    return redirect("guide_watched")
