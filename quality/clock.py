"""The app's clock: what has to happen on time without anybody pressing a button (approval deadlines and escalations,
reminders, the weekly and monthly reports, early warnings, late claims, cleaning up), once a minute.

In Docker a service of its own runs it («clock» in docker-compose.yml: `manage.py run_clock`), so it doesn't wait for
somebody to open a page. Each round leaves its time in `ClockBeat`. When that time is old (the service is stopped, or
the app runs without Docker) the pages do the work themselves, as they did before there was a service."""
import datetime
import logging
import time

from django.db import close_old_connections
from django.utils import timezone

log = logging.getLogger("quality.clock")

EVERY = 60                                  # seconds between two rounds
STOPPED_AFTER = datetime.timedelta(minutes=5)   # no round for that long = the service isn't working
_seen = {"at": None, "running": False}      # the last look at the service's beat, kept for a few seconds


def work():
    """One round. Each job runs at most once a minute per process, and none breaks the others."""
    from .reminders import run_soon
    from .workflow import sweep_soon
    run_soon()
    sweep_soon()


def beat(now=None):
    """The service did a round now."""
    from .models import ClockBeat
    ClockBeat.objects.update_or_create(pk=1, defaults={"at": now or timezone.now()})


def last_beat():
    """When the service did its last round, or None if it never did."""
    from .models import ClockBeat
    return ClockBeat.objects.filter(pk=1).values_list("at", flat=True).first()


def running(now=None):
    """Is the service doing its rounds?"""
    at = last_beat()
    return at is not None and (now or timezone.now()) - at < STOPPED_AFTER


def from_a_page():
    """Called after each page (presence.PresenceMiddleware): does the round only when the service isn't there."""
    if _seen["at"] is None or time.monotonic() - _seen["at"] > EVERY / 2:
        _seen.update(at=time.monotonic(), running=running())
    if not _seen["running"]:
        work()


def run_forever():
    """The service: a round every minute, for ever. A round that fails (the database is restarting …) is logged, and the
    next minute tries again."""
    while True:
        try:
            close_old_connections()
            work()
            beat()
        except Exception:
            log.exception("the clock's round failed")
        finally:
            close_old_connections()
        time.sleep(EVERY)
