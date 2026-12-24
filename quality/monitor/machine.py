"""Reading the machine: CPU, cores, load, memory, uptime, temperature, power and the container's memory, and the
level (good / mid / bad) of each number."""
import datetime
import glob
import logging
import os
import time

log = logging.getLogger("quality.monitor")


INTERVAL = int(os.environ.get("MONITOR_INTERVAL", "300"))


KEEP_HOURS = int(os.environ.get("MONITOR_KEEP_HOURS", "72"))


SIZES_EVERY = 3600


def limits():
    """{reading: (warning, danger)}: at or above them the number turns yellow / red. From «الإعدادات العامة»
    (cpu % busy, load per core, mem % RAM, swap %, disk % full, temp °C, db_ms to answer a simple query, backup hours since the last one,
    restore_test days since a backup was last restored as a try)."""
    from ..general import current
    from ..models.general import _server_limits
    saved = current().server_limits or {}
    return {key: tuple(saved.get(key) or default) for key, default in _server_limits().items()}


LEVEL_RANK = {"good": 0, "mid": 1, "bad": 2}


LEVEL_TEXT = {"good": "الجهاز مرتاح", "mid": "فيه ضغط", "bad": "فيه مشكلة"}


def level(key, value):
    """good / mid / bad for `value` of metric `key` (None when there's no value)."""
    if value is None:
        return None
    warn, crit = limits()[key]
    return "bad" if value >= crit else "mid" if value >= warn else "good"


def worst(levels):
    levels = [x for x in levels if x]
    return max(levels, key=LEVEL_RANK.get) if levels else "good"


# ---------------------------------------------------------------- reading the machine

def _read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def cpu_counters():
    """(busy, total) jiffies since boot, from /proc/stat."""
    line = _read("/proc/stat", "").split("\n", 1)[0].split()
    if not line or line[0] != "cpu":
        return None, None
    v = [int(x) for x in line[1:9]]          # user nice system idle iowait irq softirq steal
    idle = v[3] + v[4]
    total = sum(v)
    return total - idle, total


def cpu_between(a, b):
    """% busy between two (busy, total) readings."""
    if None in (a[0], b[0]) or b[1] <= a[1]:
        return None
    return round(100 * (b[0] - a[0]) / (b[1] - a[1]), 1)


def cpu_now(wait=0.3):
    a = cpu_counters()
    time.sleep(wait)
    return cpu_between(a, cpu_counters())


def cores():
    return os.cpu_count() or 1


def loadavg():
    parts = (_read("/proc/loadavg") or "").split()
    try:
        return tuple(float(x) for x in parts[:3])
    except ValueError:
        return None


def meminfo():
    """{total, available, used, pct, swap_total, swap_used, swap_pct} in bytes / %, or None."""
    raw = {}
    for line in (_read("/proc/meminfo") or "").splitlines():
        k, _, v = line.partition(":")
        try:
            raw[k] = int(v.split()[0]) * 1024
        except (ValueError, IndexError):
            pass
    total = raw.get("MemTotal")
    if not total:
        return None
    avail = raw.get("MemAvailable", raw.get("MemFree", 0) + raw.get("Cached", 0))
    st, sf = raw.get("SwapTotal", 0), raw.get("SwapFree", 0)
    return {"total": total, "available": avail, "used": total - avail, "pct": round(100 * (total - avail) / total, 1),
            "swap_total": st, "swap_used": st - sf, "swap_pct": round(100 * (st - sf) / st, 1) if st else None}


def uptime():
    try:
        return datetime.timedelta(seconds=int(float((_read("/proc/uptime") or "").split()[0])))
    except (ValueError, IndexError):
        return None


def temperature():
    """Hottest processor sensor in °C, or None (some machines / containers don't show any)."""
    temps = []
    for f in glob.glob("/sys/class/hwmon/hwmon*/temp*_input"):
        name = _read(os.path.join(os.path.dirname(f), "name"), "")
        if name in ("coretemp", "k10temp", "zenpower", "applesmc", "cpu_thermal"):
            temps.append(_read(f))
    if not temps:
        temps = [_read(f) for f in glob.glob("/sys/class/thermal/thermal_zone*/temp")]
    vals = []
    for t in temps:
        try:
            c = int(t) / 1000
        except (TypeError, ValueError):
            continue
        if 5 < c < 130:
            vals.append(c)
    return round(max(vals), 1) if vals else None


def power():
    """Laptop power: {"ac": True/False/None, "battery": %, "status": text} or None."""
    out, any_ = {"ac": None, "battery": None, "status": ""}, False
    for d in glob.glob("/sys/class/power_supply/*"):
        kind = _read(os.path.join(d, "type"))
        if kind == "Mains":
            out["ac"], any_ = _read(os.path.join(d, "online")) == "1", True
        elif kind == "Battery":
            try:
                out["battery"] = int(_read(os.path.join(d, "capacity")))
            except (TypeError, ValueError):
                pass
            out["status"], any_ = _read(os.path.join(d, "status"), ""), True
    return out if any_ else None


def container_memory():
    """Memory the app's own container (or service) uses, from its cgroup, in bytes."""
    v = _read("/sys/fs/cgroup/memory.current") or _read("/sys/fs/cgroup/memory/memory.usage_in_bytes")
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
