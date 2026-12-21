"""«تحليل الوقت والتاريخ» on the complaints dashboard: when the complaints of each branch happen.

- hour by hour (all the branches shown together)
- each branch in each part of the day, and the day of the week it has the most
- each day of the week in each part of the day, with the average per day
- each branch on each date (each week or month for a long period)

Counted by the time the order was made or the time the complaint was received (chosen on the page). How the day is
cut, which time it starts with and up to how many days are shown one by one: «إعدادات الشكاوى › تحليل الوقت»
(ComplaintTimeSettings). A complaint that couldn't be verified is left out, as in the branches' ranking.
Every number opens the complaints list with the same filter (hours.py)."""
import datetime
from collections import Counter

from django.utils.http import urlencode

from .. import dashboard
from ..models import COMPLAINT_TIME_CHOICES, WEEK_ORDER, WEEKDAYS, ComplaintTimeSettings
from .hours import DAY, TIME_FIELDS, band_index, bands, hour_name


def _peak(counts, names):
    """The name of the biggest count («الجمعة», or two names when they are equal). "" when nothing stands out:
    one complaint only, or more than two equal."""
    top = max(counts, default=0)
    best = [name for n, name in zip(counts, names) if n == top]
    return " و".join(best) if top > 1 and len(best) <= 2 else ""


def _shade(rows):
    """Give each cell its colour strength (0-100, of the biggest cell in the table), and mark each row's biggest."""
    top = max((c["n"] for r in rows for c in r["cells"]), default=0)
    for r in rows:
        row_top = max((c["n"] for c in r["cells"]), default=0)
        for c in r["cells"]:
            c["shade"] = round(c["n"] * 100 / top) if top else 0
            c["peak"] = c["n"] == row_top and row_top > 1
    return rows


def _date_columns(start, end, daily_up_to):
    """(columns, unit): the days one by one for a short period, else the dashboard's weeks or months."""
    if (end - start).days + 1 > daily_up_to:
        buckets, unit = dashboard._buckets(start, end)
        # the first and last week may stick out of the period: the links must not
        return [{"start": max(b["start"], start), "end": min(b["end"], end), "label": b["label"]}
                for b in buckets], unit
    days = [start + datetime.timedelta(days=i) for i in range((end - start).days + 1)]
    return [{"start": d, "end": d, "label": f"{d.day}/{d.month}", "sub": WEEKDAYS[d.weekday()]} for d in days], "day"


def _hour_bars(timed, first_hour, link):
    """The 24 hours, from the hour the day starts at."""
    counts = Counter(t.hour for _, _, t in timed)
    top = max(counts.values(), default=0)
    return [{"n": counts[h], "label": hour_name(h), "h": round(counts[h] * 100 / top) if top else 0,
             "url": link(h1=h, h2=(h + 1) % DAY)}
            for h in ((first_hour + i) % DAY for i in range(DAY))]


def analysis(qs, branches, start, end, by=""):
    """What the page shows for the complaints `qs` of `branches` between the two dates; None when there are none.
    `by`: «order» or «complaint» time; anything else = the one chosen in the settings."""
    s = ComplaintTimeSettings.get()
    by = by if by in TIME_FIELDS else s.basis
    rows = list(qs.exclude(verified="no").values_list("branch_id", "date", TIME_FIELDS[by]))
    if not rows:
        return None
    timed = [r for r in rows if r[2] is not None]
    parts = bands(s.day_start, s.band_hours)

    def part(time):
        return band_index(time.hour, s.day_start, s.band_hours)

    def link(first=start, last=end, **more):
        """The address of the list for these complaints."""
        if len(branches) == 1:
            more.setdefault("branch", branches[0].pk)
        if "h1" in more:
            more["by"] = by
        return urlencode({"from": first.isoformat(), "to": last.isoformat(), "counted": 1, **more})

    def part_cells(counts, **more):
        return [{"n": counts[i], "label": p["label"], "url": link(h1=p["start"], h2=p["end"], **more)}
                for i, p in enumerate(parts)]

    columns, unit = _date_columns(start, end, s.daily_up_to)
    of_branch = Counter(b for b, _, _ in rows)
    of_branch_part = Counter((b, part(t)) for b, _, t in timed)
    of_branch_weekday = Counter((b, d.weekday()) for b, d, _ in rows)
    of_branch_date = Counter((b, d) for b, d, _ in rows)
    of_weekday = Counter(d.weekday() for _, d, _ in rows)
    of_weekday_part = Counter((d.weekday(), part(t)) for _, d, t in timed)
    # how many Fridays … are in the period: a fair comparison when a day comes once more than another
    times = Counter((start + datetime.timedelta(days=i)).weekday() for i in range((end - start).days + 1))

    day_names = [WEEKDAYS[w] for w in WEEK_ORDER]
    with_complaints = sorted((b for b in branches if of_branch[b.pk]), key=lambda b: -of_branch[b.pk])
    by_part, by_date = [], []
    for b in with_complaints:
        peak_day = _peak([of_branch_weekday[b.pk, w] for w in WEEK_ORDER], day_names)
        head = {"name": b.name, "total": of_branch[b.pk], "url": link(branch=b.pk)}
        by_part.append({**head, "sub": f"أكتر يوم: {peak_day}" if peak_day else "",
                        "cells": part_cells({i: of_branch_part[b.pk, i] for i in range(len(parts))}, branch=b.pk)})
        by_date.append({**head, "cells": [
            {"n": sum(n for (pk, d), n in of_branch_date.items() if pk == b.pk and c["start"] <= d <= c["end"]),
             "label": c["label"], "url": link(c["start"], c["end"], branch=b.pk)} for c in columns]})
    by_weekday = [{"name": WEEKDAYS[w], "total": of_weekday[w], "url": link(wd=w),
                   "sub": f"متوسط {of_weekday[w] / times[w]:.1f}" if times[w] else "",
                   "cells": part_cells({i: of_weekday_part[w, i] for i in range(len(parts))}, wd=w)}
                  for w in WEEK_ORDER]
    of_part = Counter(part(t) for _, _, t in timed)
    return {
        "by": by, "choices": COMPLAINT_TIME_CHOICES, "parts": parts, "columns": columns, "unit": unit,
        "total": len(rows), "no_time": len(rows) - len(timed),
        "hours": _hour_bars(timed, s.day_start, link) if timed else [],
        "by_part": _shade(by_part), "by_weekday": _shade(by_weekday), "by_date": _shade(by_date),
        "peak_part": _peak([of_part[i] for i in range(len(parts))], [p["label"] for p in parts]),
        "peak_day": _peak([of_weekday[w] for w in WEEK_ORDER], day_names),
    }
