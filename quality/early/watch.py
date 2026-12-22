"""When the branches are checked, and what becomes of each warning: opened (and told once) when the problem starts,
its numbers kept up to date while it is there, ended when it is gone.

There is no scheduler: the requests of whoever is using the app call `check_soon` (reminders.run_soon), and it checks
once every «check_hours»."""
import datetime
import logging
import threading

from django.conf import settings as django_settings
from django.db import IntegrityError, close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from ..models import EarlySettings, EarlyWarning
from .measure import find
from .telling import tell

log = logging.getLogger(__name__)


def check(now=None):
    """Compare the warnings that are true now with the open ones, and tell about the new ones. Returns the new ones."""
    now = now or timezone.now()
    s = EarlySettings.get()
    with transaction.atomic():
        still_open = {(w.branch_id, w.kind, w.report): w for w in EarlyWarning.objects.filter(ended_at=None)}
        new = []
        for f in find(s, timezone.localdate(now)):
            w = still_open.pop(f.key, None)
            if w is None:
                w = _ended_lately(f, s, now)
            if w is None:
                new.append(EarlyWarning.objects.create(branch=f.branch, kind=f.kind, report=f.report, before=f.before,
                                                       now=f.now, span=f.span, started_at=now))
            else:
                w.before, w.now, w.span, w.ended_at = f.before, f.now, f.span, None
                w.save(update_fields=["before", "now", "span", "ended_at"])
        # the ones left are no longer true
        EarlyWarning.objects.filter(pk__in=[w.pk for w in still_open.values()]).update(ended_at=now)
        tell(new, s)
    return new


def _ended_lately(found, s, now):
    """The same warning, ended less than «quiet_days» ago: it opens again without telling anybody twice."""
    since = now - datetime.timedelta(days=s.quiet_days)
    return EarlyWarning.objects.filter(branch=found.branch, kind=found.kind, report=found.report,
                                       ended_at__gt=since).first()


def _take_turn(s, now):
    """True for the one request that does this round (the others find `last_check` already moved)."""
    due = Q(last_check=None) | Q(last_check__lte=now - datetime.timedelta(hours=s.check_hours))
    return EarlySettings.objects.filter(due, pk=s.pk).update(last_check=now) == 1


def check_soon(now=None, background=True):
    """Check the branches if it is time to (in a thread, so nobody's page waits for it)."""
    if not getattr(django_settings, "REMINDERS_ENABLED", True):
        return
    now = now or timezone.now()
    s = EarlySettings.get()
    if not s.enabled or not _take_turn(s, now):
        return
    if background:
        threading.Thread(target=_run, daemon=True).start()
    else:
        check(now)


def _run():
    try:
        check()
    except IntegrityError:   # another round opened the same warning at the same moment: it told about it
        log.info("early warnings: another check was running")
    except Exception:
        log.exception("early warnings failed")
    finally:
        close_old_connections()
