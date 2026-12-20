"""The numbers now, the alerts for the dashboard, the charts over time and the «موارد الجهاز» page."""
import datetime

from django.shortcuts import render
from django.utils import timezone

from ..permissions import require
from .machine import (
    INTERVAL,
    KEEP_HOURS,
    LEVEL_TEXT,
    limits,
    container_memory,
    cores,
    cpu_now,
    level,
    loadavg,
    meminfo,
    power,
    temperature,
    uptime,
    worst,
)
from .recorder import latest_sizes
from .services import backups, services
from .storage import disks

# ---------------------------------------------------------------- the page

def snapshot():
    """Everything the page shows, read now."""
    mem, load, n = meminfo(), loadavg(), cores()
    cpu = cpu_now()
    temp = temperature()
    ds = disks()
    per_core = round(load[0] / n, 2) if load else None
    lv = {"cpu": level("cpu", cpu), "load": level("load", per_core), "mem": level("mem", mem and mem["pct"]),
          "swap": level("swap", mem and mem["swap_pct"]), "temp": level("temp", temp)}
    svc = services()
    overall = worst([*lv.values(), *(d["level"] for d in ds), *(s["level"] for s in svc)])
    return {"cpu": cpu, "cores": n, "load": load, "load_per_core": per_core, "mem": mem, "temp": temp,
            "power": power(), "uptime": uptime(), "disks": ds, "disk_max": max(ds, key=lambda d: d["pct"], default=None), "services": svc, "levels": lv,
            "overall": overall, "overall_text": LEVEL_TEXT[overall], "web_mem": container_memory(),
            "sizes": latest_sizes(), "backups": backups(), "limits": limits()}


def alerts(now=None):
    """For the dashboard: what's under pressure, from the last reading (no live read: the dashboard stays fast).
    [] when all is well or there's no recent reading."""
    from ..models import ResourceSample

    now = now or timezone.now()
    row = ResourceSample.objects.filter(at__gte=now - datetime.timedelta(seconds=INTERVAL * 3)).order_by("-at").first()
    if row is None:
        return []
    per_core = row.load1 / cores() if row.load1 is not None else None
    checks = [("cpu", row.cpu, "المعالج", "%"), ("load", per_core, "الحمل لكل نواة", ""),
              ("mem", row.mem, "الذاكرة", "%"), ("swap", row.swap, "الـ Swap", "%"),
              ("disk", row.disk, "المساحة", "%"), ("temp", row.temp, "الحرارة", "°")]
    out = []
    for key, v, label, unit in checks:
        lv = level(key, v)
        if lv in ("mid", "bad"):
            out.append({"label": label, "value": f"{v:.0f}{unit}" if unit else f"{v:.2f}", "level": lv})
    return out


SERIES = [
    # key, title, unit, fixed top of the chart (None: from the data)
    ("cpu", "المعالج", "%", 100),
    ("mem", "الذاكرة (RAM)", "%", 100),
    ("load", "الحمل لكل نواة", "", None),
    ("temp", "الحرارة", "°", 100),
    ("disk", "المساحة (أكتر قرص مليان)", "%", 100),
]


RANGES = [(6, "آخر 6 ساعات"), (24, "آخر 24 ساعة"), (72, "آخر 3 أيام")]


def history(hours, now=None):
    """Charts of the stored readings for the last `hours`."""
    from ..models import ResourceSample

    now = now or timezone.now()
    start = now - datetime.timedelta(hours=hours)
    rows = list(ResourceSample.objects.filter(at__gte=start).order_by("at"))
    n = cores()
    out = []
    for key, title, unit, top in SERIES:
        if key == "load":
            pts = [(r.at, round(r.load1 / n, 2)) for r in rows if r.load1 is not None]
        else:
            pts = [(r.at, getattr(r, key)) for r in rows if getattr(r, key) is not None]
        if not pts:
            continue
        vals = [v for _, v in pts]
        warn, crit = limits()[key]
        hi = top or max(max(vals) * 1.15, crit * 1.1)
        out.append({"key": key, "title": title, "unit": unit,
                    "now": vals[-1], "avg": round(sum(vals) / len(vals), 1 if unit else 2), "max": max(vals),
                    "level": level(key, vals[-1]), "max_level": level(key, max(vals)),
                    "chart": line_chart(pts, start, now, hi, warn, crit, hours)})
    return {"charts": out, "count": len(rows), "first": rows[0].at if rows else None}


def line_chart(points, start, end, top, warn, crit, hours, width=460, height=150):
    """SVG geometry: one line over time, breaks where readings are missing, dashed lines at the limits."""
    left, right, pad_top, bottom = 34, 8, 8, 22
    pw, ph = width - left - right, height - pad_top - bottom
    span = (end - start).total_seconds() or 1

    def x(t):
        return round(left + (t - start).total_seconds() / span * pw, 1)

    def y(v):
        return round(pad_top + (1 - min(v, top) / top) * ph, 1)

    segs, cur, last_t = [], [], None
    for t, v in points:
        if last_t is not None and (t - last_t).total_seconds() > INTERVAL * 3 and cur:
            segs.append(cur)
            cur = []
        cur.append((x(t), y(v)))
        last_t = t
    if cur:
        segs.append(cur)
    paths = []
    for s in segs:
        if len(s) == 1:
            s = [(s[0][0] - 1.5, s[0][1]), (s[0][0] + 1.5, s[0][1])]
        paths.append("M" + " L".join(f"{a},{b}" for a, b in s))
    fmt = (lambda v: f"{v:g}") if top <= 5 else (lambda v: f"{v:.0f}")
    yticks = [{"y": y(v), "v": fmt(v)} for v in (0, top / 2, top)]
    limits = [{"y": y(v), "cls": c} for v, c in ((warn, "mid"), (crit, "bad")) if v < top]
    step = {6: 1, 24: 6, 72: 24}.get(hours, max(1, hours // 4))
    local_end = timezone.localtime(end)
    tick = local_end.replace(minute=0, second=0, microsecond=0)
    if step >= 24:
        tick = tick.replace(hour=0)
    else:
        tick -= datetime.timedelta(hours=tick.hour % step)
    xlabels = []
    while tick > start:
        if tick <= end:
            label = tick.strftime("%H:%M") if step < 24 else f"{tick.day}/{tick.month}"
            xlabels.append({"x": x(tick), "label": label})
        tick -= datetime.timedelta(hours=step)
    xlabels = [lb for lb in xlabels if left + 12 < lb["x"] < width - right - 12]
    lx, ly = x(points[-1][0]), y(points[-1][1])
    return {"w": width, "h": height, "left": left, "right": width - right, "top": pad_top, "bottom": pad_top + ph,
            "paths": paths, "yticks": yticks, "limits": limits, "xlabels": xlabels, "last": {"x": lx, "y": ly}}


@require("server.view")
def server(request):
    hours = request.GET.get("h")
    hours = int(hours) if hours in {str(h) for h, _ in RANGES} else 24
    return render(request, "quality/server.html", {**snapshot(), **history(hours), "hours": hours, "ranges": RANGES,
                                                   "interval_min": INTERVAL // 60, "keep_hours": KEEP_HOURS})
