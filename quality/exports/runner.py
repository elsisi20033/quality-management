"""Making the requested reports in the background, one after the other, and telling the person when each is ready.

`start` keeps the request (status «waiting») and wakes a worker: a thread of this server process that takes the
waiting requests one by one (oldest first) until none is left. At most «عدد التقارير اللي بتتجهز في نفس الوقت»
(«الإعدادات العامة») are worked on at once, counted in the database so it holds across the server's processes.
`tidy` (once a minute, from reminders.run_soon) wakes the workers again after a restart, marks as failed a report
stuck longer than the setting and deletes the files older than «التقرير الجاهز يفضل موجود»."""
import datetime
import logging
import threading

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import close_old_connections, transaction
from django.utils import timezone

from .. import alerts
from ..deleted import for_good
from ..general import current as general
from ..models import Notification, ReportExport
from .registry import source

log = logging.getLogger(__name__)

_lock = threading.Lock()
_workers = {"n": 0}   # worker threads running in this process


class Refused(ValueError):
    """Why a report isn't made, in words for the person who asked."""


def _scope(user):
    """What the person can see now (kept with the request, see `still_sees`)."""
    from ..permissions import allowed_branches, caps_of
    return {"branches": sorted(allowed_branches(user).values_list("pk", flat=True)), "caps": sorted(caps_of(user))}


def still_sees(job):
    """Does the person still see everything they saw when they asked for this file?"""
    now = _scope(job.user)
    return all(set(job.scope.get(k, ())) <= set(now[k]) for k in now)


def start(user, source_key, fmt, params, base_url=""):
    """Ask for a report: keep the request and have it made in the background (the worker starts once the database
    transaction is saved, so it finds the request). Returns the ReportExport. Raises PermissionDenied when the person may not ask for it, ValueError for an
    unknown format."""
    from django.core.exceptions import PermissionDenied
    src = source(source_key)
    if fmt not in src.formats:
        raise ValueError(f"unknown format {fmt}")
    params = src.clean(params)
    if not src.may(user, params):
        raise PermissionDenied
    title = src.describe(user, params)[:200]
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)   # two requests at once are counted one by one
        if user.report_exports.filter(status__in=("waiting", "working")).count() >= general().export_waiting:
            raise Refused("عندك تقارير كتير لسه بتتجهز. استنى لما واحد منهم يخلص واطلب تاني.")
        job = ReportExport.objects.create(user=user, source=source_key, fmt=fmt, params=params, base_url=base_url,
                                          title=title, scope=_scope(user))
        transaction.on_commit(kick)
    return job


def kick():
    """Wake one more worker in this process, unless enough are already working."""
    if not getattr(settings, "EXPORT_THREADS", True):
        return
    with _lock:
        if _workers["n"] >= general().export_parallel:
            return
        _workers["n"] += 1
    threading.Thread(target=_work, daemon=True, name="report-export").start()


def _work():
    try:
        while True:
            job = _next()
            if job is None:
                break
            run(job)
    except Exception:
        log.exception("report export worker stopped")
    finally:
        with _lock:
            _workers["n"] -= 1
        close_old_connections()


def _claim(job):
    """Mark `job` as being made, if it is still waiting (another worker may have taken it). True if this one got it."""
    return ReportExport.objects.filter(pk=job.pk, status="waiting").update(
        status="working", started_at=timezone.now()) == 1


def _next():
    """The oldest waiting request, now marked as being made by this worker (None when there's none, or when as
    many as the setting allows are already being made)."""
    while True:
        if ReportExport.objects.filter(status="working").count() >= general().export_parallel:
            return None
        job = ReportExport.objects.filter(status="waiting").order_by("created_at", "id").first()
        if job is None:
            return None
        if _claim(job):
            return job


def work_now():
    """Make every waiting request here, without a thread (the tests, and a command run by hand)."""
    while (job := _next()) is not None:
        run(job)


def run(job):
    """Make the file of a request that is marked as being made, keep it and tell the person."""
    src = source(job.source)
    try:
        content, name = src.make(job.user, job.fmt, job.params, job.base_url)
    except Exception as exc:
        log.exception("report export %s failed", job.pk)
        _finish(job, "failed", error=str(exc)[:300])
        return
    job.file.save(f"{job.pk}-{job.created_at:%Y%m%d%H%M%S}.{job.fmt}", ContentFile(content), save=False)
    job.filename = name[:200]
    _finish(job, "done")


def _finish(job, status, error=""):
    job.status, job.error, job.finished_at = status, error, timezone.now()
    job.save(update_fields=["file", "filename", "status", "error", "finished_at"])
    tell(job)


def tell(job):
    """The bell (and phone) notification to the person who asked: ready, or it didn't work."""
    from django.urls import reverse
    code = "exports.ready" if job.status == "done" else "exports.failed"
    text = alerts.text(code, التقرير=job.title, النوع=job.get_fmt_display())
    if text and job.user.is_active:
        url = reverse("export_file", args=[job.pk]) if job.status == "done" else reverse("exports")
        Notification.objects.create(user=job.user, url=url, text=text[:300], kind="exports")


def tidy(now=None):
    """Once a minute: fail the stuck requests, delete the old ones and wake the workers for what's waiting."""
    now = now or timezone.now()
    s = general()
    for job in ReportExport.objects.filter(status="working",
                                           started_at__lt=now - datetime.timedelta(minutes=s.export_stuck_min)):
        _finish(job, "failed", error="وقف وهو بيتجهز")
    with for_good():   # files the app made by itself: nothing for «المحذوفات»
        for job in ReportExport.objects.filter(created_at__lt=now - datetime.timedelta(days=s.export_keep_days)):
            job.delete()
    if ReportExport.objects.filter(status="waiting").exists():
        kick()
