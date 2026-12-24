"""Taking a sample every few minutes in a background thread and keeping it for a few days."""
import datetime
import os
import random
import tempfile
import threading
import time

from django.db import close_old_connections, connection
from django.db.models import Q
from django.utils import timezone

from .machine import (
    INTERVAL,
    KEEP_HOURS,
    SIZES_EVERY,
    cpu_between,
    cpu_counters,
    cpu_now,
    loadavg,
    log,
    meminfo,
    temperature,
)
from .services import backups
from .storage import disks, sizes

try:
    import fcntl
except ImportError:  # Windows (a developer's machine): it has no fcntl
    fcntl = None

# ---------------------------------------------------------------- the readings

# a reading that has the folder sizes (taken once an hour)
SIZED = Q(db_bytes__isnull=False) | Q(media_bytes__isnull=False) | Q(backups_bytes__isnull=False)


def record(now=None):
    """Store one reading (skipped if the last one is too recent, e.g. a second worker got here too)."""
    from ..models import ResourceSample

    now = now or timezone.now()
    prev = ResourceSample.objects.order_by("-at").first()
    if prev and (now - prev.at).total_seconds() < INTERVAL * 0.8:
        return None
    busy, total = cpu_counters()
    cpu = None
    if prev and prev.cpu_total and total and (now - prev.at).total_seconds() < INTERVAL * 3:
        cpu = cpu_between((prev.cpu_busy, prev.cpu_total), (busy, total))
    if cpu is None:
        cpu = cpu_now(0.5)
    mem, load = meminfo(), loadavg()
    ds = disks()
    row = ResourceSample(at=now, cpu=cpu, load1=load[0] if load else None,
                         mem=mem["pct"] if mem else None, swap=mem["swap_pct"] if mem else None,
                         disk=max((d["pct"] for d in ds), default=None), temp=temperature(),
                         cpu_busy=busy, cpu_total=total)
    seen = backups()
    row.backups = seen if seen["readable"] else None
    since = now - datetime.timedelta(seconds=SIZES_EVERY - 60)
    if not ResourceSample.objects.filter(SIZED, at__gte=since).exists():
        for k, v in sizes().items():
            setattr(row, k, v)
    row.save()
    ResourceSample.objects.filter(at__lt=now - datetime.timedelta(hours=KEEP_HOURS)).delete()
    return row


def latest_sizes():
    from ..models import ResourceSample
    row = ResourceSample.objects.filter(SIZED).order_by("-at").first()
    if row is None:
        return {**sizes(), "at": None}
    return {"db_bytes": row.db_bytes, "media_bytes": row.media_bytes, "backups_bytes": row.backups_bytes,
            "at": row.at}


def _lock():
    f = open(os.path.join(tempfile.gettempdir(), "quality-monitor.lock"), "w")
    try:
        # shortcut: no lock on Windows, where the app runs as one process; needed if it ever runs several there
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def _loop():
    time.sleep(random.uniform(5, 20))
    held = None
    while True:
        try:
            held = held or _lock()
            if held:
                close_old_connections()
                record()
        except Exception:
            log.exception("resource monitor")
        finally:
            connection.close()
        time.sleep(INTERVAL)


_started = False


def start():
    """Start taking readings in this process (gunicorn calls this in each worker; one of them wins the lock)."""
    global _started
    if _started or os.environ.get("MONITOR_OFF") == "1":
        return
    _started = True
    threading.Thread(target=_loop, name="resource-monitor", daemon=True).start()
