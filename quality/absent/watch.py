"""When the accounts are checked, and keeping the list of absent people (AbsentPerson) as it is now.

Called once a minute with the other timed work (reminders.run_soon); it checks once every «check_hours»."""
import datetime
import logging
import threading

from django.conf import settings as django_settings
from django.db import IntegrityError, close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from ..models import AbsentPerson, AbsentSettings
from .measure import find
from .telling import tell

log = logging.getLogger(__name__)


def check(now=None):
    """Update the list: new people are added, the numbers of the others change, whoever is back goes away. Then the
    managers are told. Returns the list."""
    now = now or timezone.now()
    s = AbsentSettings.get()
    found = find(s, now)
    with transaction.atomic():
        AbsentPerson.objects.exclude(user__in=[f.user.pk for f in found]).delete()
        rows = []
        for f in found:
            row, _ = AbsentPerson.objects.update_or_create(user=f.user, defaults={
                "since": f.since, "reports": f.reports, "claims": f.claims, "items": f.items, "late": f.late,
                "checked_at": now})
            row.user = f.user   # with the profile already read
            rows.append(row)
        tell(rows, s, now)
    return rows


def _take_turn(s, now):
    """True for the one request that does this round (the others find `last_check` already moved)."""
    due = Q(last_check=None) | Q(last_check__lte=now - datetime.timedelta(hours=s.check_hours))
    return AbsentSettings.objects.filter(due, pk=s.pk).update(last_check=now) == 1


def check_soon(now=None, background=True):
    """Check the accounts if it is time to (in a thread, so nobody's page waits for it)."""
    if not getattr(django_settings, "REMINDERS_ENABLED", True):
        return
    now = now or timezone.now()
    s = AbsentSettings.get()
    if not s.enabled or not _take_turn(s, now):
        return
    if background:
        threading.Thread(target=_run, daemon=True).start()
    else:
        check(now)


def _run():
    try:
        check()
    except IntegrityError:   # another round added the same person at the same moment: it told about them
        log.info("absent accounts: another check was running")
    except Exception:
        log.exception("absent accounts failed")
    finally:
        close_old_connections()
