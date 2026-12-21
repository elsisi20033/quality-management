"""«القراءات»: the numbers typed for reading items (e.g. a fridge's temperature), per branch over time, against the
allowed range. One small chart per branch for the chosen item (one line each, so no legend), drawn on the server
as SVG; out-of-range readings are red with their value written on them, and every reading has a tooltip. A table
of the same readings is underneath."""
import datetime
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone

from .models import Evaluation, EvaluationLine, Item, range_label
from .permissions import can, kinds_seen
from .workflow import scope_for

PERIODS = [("30", "30 يوم"), ("90", "90 يوم"), ("365", "سنة")]
W, H = 560, 190
LEFT, RIGHT, TOP, BOTTOM = 46, 14, 14, 28


def measured_items(user):
    return list(Item.objects.filter(active=True, kind__in=kinds_seen(user))
                .filter(Q(min_value__isnull=False) | Q(max_value__isnull=False)).order_by("kind", "order", "id"))


def in_range(line):
    """The reading is inside the range that was allowed when it was typed."""
    v = line.value
    return (line.min_value is None or v >= line.min_value) and (line.max_value is None or v <= line.max_value)


def reading_lines(user, item, start, end):
    """The readings of `item` between two dates, in the reports this person may see, oldest first."""
    visible = scope_for(user, Evaluation.objects.filter(date__gte=start, date__lte=end))
    return list(EvaluationLine.objects.filter(item=item, value__isnull=False, evaluation__in=visible.values("pk"))
                .select_related("evaluation__branch", "evaluation__created_by")
                .order_by("evaluation__date", "evaluation__night", "evaluation_id"))


def _ticks(lo, hi, n=4):
    """About n round numbers between lo and hi."""
    span = hi - lo or 1
    raw = span / n
    mag = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 1
    step = min((m * mag for m in (0.1, 0.2, 0.5, 1, 2, 5, 10) if m * mag >= raw), default=raw)
    first = (lo // step + 1) * step
    out, t = [], first
    while t < hi:
        out.append(round(t, 6))
        t += step
    return out


def panel(branch, lines, item, start, end):
    """One branch's chart: coordinates for the SVG template."""
    values = [float(l.value) for l in lines]
    limits = [float(x) for x in (item.min_value, item.max_value) if x is not None]
    lo, hi = min(values + limits), max(values + limits)
    pad = (hi - lo) * 0.12 or 1
    lo, hi = lo - pad, hi + pad
    days = max((end - start).days, 1)
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM

    def x(d, night=False):
        return round(LEFT + ((d - start).days + (0.6 if night else 0.3)) / (days + 1) * pw, 1)

    def y(v):
        return round(TOP + (hi - v) / (hi - lo) * ph, 1)

    points = []
    for l in lines:
        e = l.evaluation
        who = e.created_by.first_name or e.created_by.username if e.created_by else ""
        ok = in_range(l)
        points.append({"x": x(e.date, e.night), "y": y(float(l.value)), "ok": ok, "label": f"{l.value.normalize():f}",
                       "tip": f"{e.date:%Y-%m-%d}{' (ليلية)' if e.night else ''} · {l.value_label}"
                              f"{'' if ok else ' — برّه المسموح'}{' · ' + who if who else ''}",
                       "url": f"/evaluations/{e.pk}/#line-{l.pk}"})
    band_top = y(float(item.max_value)) if item.max_value is not None else TOP
    band_bottom = y(float(item.min_value)) if item.min_value is not None else TOP + ph
    out = [p for p in points if not p["ok"]]
    last = lines[-1] if lines else None
    return {
        "branch": branch, "points": points, "path": " ".join(f"{p['x']},{p['y']}" for p in points),
        "band": {"y": band_top, "h": max(band_bottom - band_top, 0)},
        "limits": [{"y": y(float(v)), "label": f"{v.normalize():f} {item.unit}".strip()}
                   for v in (item.min_value, item.max_value) if v is not None],
        "grid": [{"y": y(t), "label": f"{t:g}"} for t in _ticks(lo, hi)],
        "xlabels": [{"x": x(d), "label": f"{d.day}/{d.month}"}
                    for d in (start, start + datetime.timedelta(days=days // 2), end)],
        "count": len(points), "out": len(out), "last": last,
        "last_ok": in_range(last) if last else None,
        # only the last reading and the out-of-range ones get their value written (never every point)
        "labelled": out + ([points[-1]] if points and points[-1]["ok"] else []),
    }


def readings(request):
    if not can(request.user, "analysis.view"):
        raise PermissionDenied
    items = measured_items(request.user)
    item = next((i for i in items if str(i.pk) == request.GET.get("item")), items[0] if items else None)
    period = request.GET.get("period") if request.GET.get("period") in dict(PERIODS) else "30"
    end = timezone.localdate()
    start = end - datetime.timedelta(days=int(period) - 1)
    panels, rows = [], []
    if item:
        lines = reading_lines(request.user, item, start, end)
        by_branch = {}
        for l in lines:
            by_branch.setdefault(l.evaluation.branch, []).append(l)
        panels = [panel(b, ls, item, start, end) for b, ls in by_branch.items()]
        panels.sort(key=lambda p: (-p["out"], p["branch"].name))   # most out of range first
        rows = [{"line": l, "ok": in_range(l)} for l in reversed(lines)]
    total = sum(p["count"] for p in panels)
    out = sum(p["out"] for p in panels)
    return render(request, "quality/readings.html", {
        "items": items, "item": item, "period": period, "periods": PERIODS, "panels": panels, "rows": rows,
        "range": range_label(item.min_value, item.max_value, item.unit) if item else "",
        "total": total, "out": out, "out_pct": round(out * 100 / total) if total else None,
        "W": W, "H": H, "plot_left": LEFT, "plot_width": W - LEFT - RIGHT, "plot_right": W - RIGHT, "plot_bottom": H - BOTTOM,
        "start": start, "end": end, "zero": Decimal("0"),
    })
