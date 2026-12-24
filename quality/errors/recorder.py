"""Keeps what broke: the faults of the pages (Django's «django.request», answers 500) and those of the background work
(every `log.exception` of the app). They come from the logging handler in config/error_log.py.

The same fault again adds one to its row. The alert goes out the first time, and again when a fault marked as fixed
comes back."""
import datetime
import hashlib
import re
import traceback
from pathlib import Path

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

APP = Path(__file__).resolve().parents[2]   # the project's folder
LONGEST_TRACE = 12000


def _place(exc):
    """«quality/plans.py: week_status»: the last step of the fault that is in the app's own code."""
    steps = traceback.extract_tb(exc.__traceback__)
    own = [s for s in steps if s.filename.startswith(str(APP)) and "site-packages" not in s.filename]
    step = (own or steps or [None])[-1]
    if step is None:
        return ""
    return f"{step.filename.removeprefix(str(APP)).lstrip('/')}: {step.name}"


def safe_path(path):
    """The page's address without what opens a door: a long piece (an invitation's code) is written as «…»."""
    return re.sub(r"[^/]{25,}", "…", path)[:300]


def _what(record):
    """(key, the fields to keep) of a log record."""
    exc = record.exc_info[1] if record.exc_info else None
    if exc is not None:
        name, place = type(exc).__name__, _place(exc)
        title = f"{name}: {exc}"
        trace = "".join(traceback.format_exception(exc))[-LONGEST_TRACE:]
    else:
        name, place, title, trace = record.msg, record.name, record.getMessage(), ""
    request = getattr(record, "request", None)
    user = getattr(request, "user", None)
    signed_in = user is not None and user.is_authenticated
    key = hashlib.sha256(f"{name}|{place}".encode()).hexdigest()[:40]
    return key, {
        "title": title[:300], "place": place[:200], "trace": trace.replace("\x00", ""),
        "path": safe_path(getattr(request, "path", "")), "method": getattr(request, "method", None) or "",
        "user_label": (user.get_full_name() or user.username)[:150] if signed_in else ""}


def keep(record):
    """Counts the fault on its row, or makes the row and tells about it."""
    from ..models import AppError
    key, fields = _what(record)
    now = timezone.now()
    with transaction.atomic():
        again = AppError.objects.filter(key=key).update(times=F("times") + 1, last_at=now, **fields)
        came_back = again and AppError.objects.filter(key=key, fixed_at__isnull=False).update(fixed_at=None)
    if not again:
        try:
            with transaction.atomic():
                AppError.objects.create(key=key, first_at=now, last_at=now, **fields)
        except IntegrityError:   # the same fault at the same moment in another request: that one told about it
            AppError.objects.filter(key=key).update(times=F("times") + 1, last_at=now)
            return
    if came_back or not again:
        tell(fields)


def tell(fields):
    """The alert «خطأ جديد» to whoever its settings choose (the system admins at first)."""
    from django.urls import reverse

    from .. import alerts
    from ..security import _admins
    from ..workflow import notify
    codes = alerts.who("errors.new")
    people = (_admins() if "admins" in codes else []) + alerts.job_people(codes)
    text = alerts.text("errors.new", الخطأ=fields["title"][:120], الصفحة=fields["path"] or "شغل في الخلفية")
    notify(people, text, reverse("errors"))


def tidy(now=None):
    """Deletes the faults that didn't happen for «الأخطاء تتمسح بعد» days."""
    from ..general import current
    from ..models import AppError
    before = (now or timezone.now()) - datetime.timedelta(days=current().errors_keep_days)
    AppError.objects.filter(last_at__lt=before).delete()
