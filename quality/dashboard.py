"""Management dashboard: branch comparison, trend over time, weakest items and sections,
recurring problems and visit coverage — all limited to the branches the user may see.

Every number is a visit percentage (score / max score of that visit), averaged over visits,
the same rule as the PDF / Excel reports. Grades: from «الإعدادات العامة» (general.py).
"""
import datetime
from collections import OrderedDict, defaultdict
from decimal import Decimal

from django.db.models import Max

from .dates import day_of
from .insights import Targets, company_problems, few_visits, mark
from .labels import auto_short
from .permissions import unapproved_q
from .models import LOCATION_TYPES, Evaluation, EvaluationLine, Item, any_report, report_of, report_types, rtype
from .report import STATUS, problem_status

D0 = Decimal("0")
PRESETS = OrderedDict([
    ("30", "آخر 30 يوم"),
    ("90", "آخر 3 شهور"),
    ("month", "الشهر ده"),
    ("year", "السنة دي"),
    ("custom", "فترة محددة"),
])


def default_preset():
    """The period the dashboard opens on («الإعدادات العامة»; one no longer offered falls back to this month)."""
    from .general import current
    p = current().dashboard_period
    return p if p in PRESETS and p != "custom" else "month"


AR_MONTHS_SHORT = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
                   "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def grade(pct):
    """good / mid / bad (None for no percentage), by the grades in «الإعدادات العامة»."""
    from .general import grade as grade_of
    return grade_of(pct)


def _q(value):
    return value.quantize(Decimal("0.1"))


def _avg(values):
    values = [v for v in values if v is not None]
    return _q(sum(values, D0) / len(values)) if values else None


def _parse(value):
    return day_of(value)


def period(params, today):
    """(preset, start, end) from the query string; default: the current calendar month."""
    default = default_preset()
    preset = params.get("p") if params.get("p") in PRESETS else default
    if preset == "custom":
        start, end = _parse(params.get("from")), _parse(params.get("to"))
        if start and end:
            return preset, min(start, end), max(start, end)
        if start or end:
            return preset, start or end, end or today
        preset = default
    if preset == "30":
        return preset, today - datetime.timedelta(days=29), today
    if preset == "month":
        return preset, today.replace(day=1), today
    if preset == "year":
        return preset, today.replace(month=1, day=1), today
    return preset, today - datetime.timedelta(days=89), today


def hides(hide, kind):
    """Are the unapproved visits of this report type left out? (`hide` as in load_visits)"""
    return hide is True or bool(hide) and kind in hide


def load_visits(branch_ids, start, end, kind="quality", hide=False, dept=None, authors=None):
    """Visits (oldest first) with their lines, read as plain values (one query). `hide`: leave out the visits not
    approved yet: True, or the report types to do it for (permissions.unapproved_hidden). The branch's lines only: the items of
    another department (quality/owned/) are left out, or, with `dept` (its id), only that department's are read.
    `authors`: only the visits of these people (a report seen by person: permissions.dashboard_scope)."""
    from .owned.common import moved_count   # here: owned/ reads this file
    rows = (EvaluationLine.objects
            .filter(evaluation__branch_id__in=branch_ids, evaluation__date__gte=start, evaluation__date__lte=end,
                    evaluation__deleted_at__isnull=True, evaluation__kind=kind))
    rows = rows.filter(department_id=dept) if dept else rows.filter(department__isnull=True)
    if dept and not moved_count():   # what a claim moved to the department is listed, not rated (owned/moved.py)
        rows = rows.filter(claimed_at__isnull=True)
    if authors is not None:
        rows = rows.filter(evaluation__created_by_id__in=authors)
    if hides(hide, kind):
        rows = rows.exclude(unapproved_q("evaluation__"))
    rows = (rows.order_by("evaluation__date", "evaluation_id", "id")
            .values_list("evaluation_id", "evaluation__date", "evaluation__branch_id", "id",
                         "item_id", "item_name", "section", "max_score", "rating", "out_of", "problem", "label"))
    visits = OrderedDict()
    for eid, date, branch_id, line_id, item_id, item_name, section, max_score, rating, out_of, problem, label in rows:
        v = visits.setdefault(eid, {"id": eid, "date": date, "branch": branch_id, "score": D0, "max": D0, "lines": []})
        score = max_score * rating / (out_of or 2)
        v["score"] += score
        v["max"] += max_score
        v["lines"].append({"id": line_id, "label": label, "key": item_id or item_name, "item_id": item_id, "name": item_name,
                           "section": section or "بدون قسم", "max": max_score, "score": score, "rating": rating,
                           "problem": problem})
    out = []
    for v in visits.values():
        if v["max"]:
            v["pct"] = _q(v["score"] / v["max"] * 100)
            out.append(v)
    return out


def _buckets(start, end):
    """Weekly buckets (weeks start on Saturday) for ranges up to ~3 months, monthly otherwise."""
    if (end - start).days <= 100:
        first = start - datetime.timedelta(days=(start.weekday() - 5) % 7)  # Saturday on/before start
        out = []
        d = first
        while d <= end:
            out.append({"start": d, "end": d + datetime.timedelta(days=6), "label": f"{d.day}/{d.month}"})
            d += datetime.timedelta(days=7)
        return out, "week"
    out = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
        label = AR_MONTHS_SHORT[m - 1] + (f" {y % 100:02d}" if start.year != end.year else "")
        out.append({"start": datetime.date(y, m, 1), "end": nxt - datetime.timedelta(days=1), "label": label})
        y, m = nxt.year, nxt.month
    return out, "month"


def trend(visits, start, end):
    buckets, unit = _buckets(start, end)
    for b in buckets:
        pcts = [v["pct"] for v in visits if b["start"] <= v["date"] <= b["end"]]
        b["n"] = len(pcts)
        b["avg"] = _avg(pcts)
    return {"unit": unit, "buckets": buckets, "chart": trend_chart(buckets)}


def trend_chart(buckets, width=460, height=250):
    """SVG geometry for a one-series line chart (gaps where a period had no visit)."""
    left, right, top, bottom = 34, 10, 16, 28
    pw, ph = width - left - right, height - top - bottom
    values = [b["avg"] for b in buckets if b["avg"] is not None]
    if not values:
        return None
    from .general import current
    good, mid = current().grade_good, current().grade_mid
    lo = min(50, mid, int(min(values) // 10 * 10))   # keep the grade lines visible, zoom a little on low scores
    n = len(buckets)
    step = pw / max(n - 1, 1)

    def x(i):
        return round(left + (i * step if n > 1 else pw / 2), 1)

    def y(p):
        return round(top + (100 - float(p)) / (100 - lo) * ph, 1)

    points, segments, current = [], [], []
    for i, b in enumerate(buckets):
        if b["avg"] is None:
            if current:
                segments.append(current)
            current = []
            continue
        pt = {"x": x(i), "y": y(b["avg"]), "b": b, "grade": grade(b["avg"])}
        points.append(pt)
        current.append(pt)
    if current:
        segments.append(current)
    paths = [" ".join(("M" if j == 0 else "L") + f"{p['x']},{p['y']}" for j, p in enumerate(seg)) for seg in segments]
    ticks = [t for t in range(lo, 101, 10)]
    every = max(1, -(-n // 6))   # at most ~6 x labels
    return {
        "w": width, "h": height, "left": left, "right": width - right, "top": top, "bottom": height - bottom,
        "paths": paths, "points": points,
        "yticks": [{"v": t, "y": y(t)} for t in ticks],
        "goals": [{"v": g, "y": y(g), "label": label} for g, label in ((good, "ممتاز"), (mid, "مقبول")) if g >= lo],
        "xlabels": [{"x": x(i), "label": buckets[i]["label"]} for i in _label_indexes(n, every)],
        "last": points[-1],
        # value label above the last point, unless the line comes down into it from above
        "last_dy": 22 if len(points) > 1 and points[-2]["y"] < points[-1]["y"] else -12,
    }


def _label_indexes(n, every):
    """Every `every`-th bucket, always ending on the last one, without two labels side by side."""
    idx = list(range(n - 1, -1, -every))[::-1]
    if idx and idx[0] != 0 and idx[0] >= every // 2 + 1:
        idx.insert(0, 0)
    return idx


def build(branches_qs, params, today, hide=False, kinds=None, authors_of=None):
    """`hide`: leave out the visits not approved yet (see load_visits). `kinds`: the report types this person may see
    (None = every type seen by branch); `authors_of(report)`: whose reports of it are counted (None = everyone's)."""
    preset, start, end = period(params, today)
    type_ = params.get("type") if params.get("type") in dict(LOCATION_TYPES) else ""
    scope = branches_qs.filter(active=True)
    if type_:
        scope = scope.filter(type=type_)
    branch_choices = list(scope)
    chosen = params.get("branch") if (params.get("branch") or "").isdigit() else ""
    branches = [b for b in branch_choices if str(b.pk) == chosen] if chosen else branch_choices
    if chosen and not branches:
        chosen = ""
        branches = branch_choices
    ids = [b.pk for b in branches]
    by_id = {b.pk: b for b in branches}

    report = report_of(params.get("report")) if kinds is None else any_report(params.get("report"))
    if kinds is not None and report not in kinds:   # a report this person may not see: their first one
        report = kinds[0] if kinds else report
    authors = authors_of(report) if authors_of else None
    visits = load_visits(ids, start, end, report, hide, authors=authors)
    span = (end - start).days + 1
    prev_end = start - datetime.timedelta(days=1)
    prev_visits = load_visits(ids, prev_end - datetime.timedelta(days=span - 1), prev_end, report, hide,
                              authors=authors)

    labels = dict(Item.objects.filter(pk__in={l["item_id"] for v in visits for l in v["lines"] if l["item_id"]})
                  .values_list("pk", "short_name"))

    def label(line):
        return labels.get(line["item_id"]) or auto_short(line["name"])

    # ---- per branch
    per_branch = defaultdict(list)
    for v in visits:
        per_branch[v["branch"]].append(v)
    last_qs = Evaluation.objects.filter(branch_id__in=ids, kind=report, date__lte=end)
    if authors is not None:
        last_qs = last_qs.filter(created_by_id__in=authors)
    if hides(hide, report):
        last_qs = last_qs.exclude(unapproved_q())
    last_ever = dict(last_qs
                     .values("branch_id").annotate(d=Max("date")).values_list("branch_id", "d"))

    rows, problems = [], []
    status_counts = {k: 0 for k in STATUS}
    for b in branches:
        vs = per_branch.get(b.pk, [])
        if not vs:
            continue
        # problems: each item's ratings across this branch's visits, oldest first
        trails = OrderedDict()
        for i, v in enumerate(vs):
            for l in v["lines"]:
                t = trails.setdefault(l["key"], {"line": l, "ratings": [None] * len(vs), "flags": [None] * len(vs)})
                t["ratings"][i] = l["rating"]
                t["flags"][i] = l["problem"]
        rec = opn = 0
        for t in trails.values():
            st = problem_status(t["flags"])
            if st is None:
                continue
            status_counts[st] += 1
            if st == "recurring":
                rec += 1
                problems.append({"branch": b, "label": label(t["line"]), "full": t["line"]["name"],
                                 "section": t["line"]["section"], "key": t["line"]["key"],
                                 "times": sum(1 for f in t["flags"] if f),
                                 "seen": sum(1 for r in t["ratings"] if r is not None),
                                 "last": [r for r in t["ratings"] if r is not None][-1]})
            elif st == "open":
                opn += 1
        avg = _avg([v["pct"] for v in vs])
        rows.append({
            "branch": b, "visits": len(vs), "avg": avg, "grade": grade(avg),
            "last": vs[-1]["pct"], "last_date": vs[-1]["date"], "last_id": vs[-1]["id"],
            "delta": (vs[-1]["pct"] - vs[0]["pct"]) if len(vs) > 1 else None,
            "recurring": rec, "open": opn,
        })
    rows.sort(key=lambda r: (r["avg"], r["branch"].order, r["branch"].name))
    problems.sort(key=lambda p: (-p["times"], p["last"], p["branch"].name))

    visited = {r["branch"].pk for r in rows}
    not_visited = sorted(
        ({"branch": b, "last": last_ever.get(b.pk),
          "days": (today - last_ever[b.pk]).days if last_ever.get(b.pk) else None}
         for b in branches if b.pk not in visited),
        key=lambda r: (r["last"] is not None, r["last"] or datetime.date.min))

    # ---- weakest items (most points lost) and sections, over all visits in the period
    items = OrderedDict()
    sections = OrderedDict()
    branch_sections = {}
    for v in visits:
        for l in v["lines"]:
            it = items.setdefault(l["key"], {"label": label(l), "full": l["name"], "section": l["section"],
                                             "seen": 0, "bad": 0, "zeros": 0, "lost": D0, "max": D0,
                                             "branches": set()})
            it["seen"] += 1
            it["max"] += l["max"]
            it["lost"] += l["max"] - l["score"]
            if l["problem"]:
                it["bad"] += 1
                it["branches"].add(v["branch"])
            if l["rating"] == 0:
                it["zeros"] += 1
            s = sections.setdefault(l["section"], [D0, D0])
            s[0] += l["score"]
            s[1] += l["max"]
            s = branch_sections.setdefault((v["branch"], l["section"]), [D0, D0])
            s[0] += l["score"]
            s[1] += l["max"]
    weak = []
    for it in items.values():
        if not it["bad"]:
            continue
        it["fail_rate"] = round(it["bad"] * 100 / it["seen"])
        it["pct"] = _q((it["max"] - it["lost"]) / it["max"] * 100) if it["max"] else None
        it["branch_names"] = [by_id[i].name for i in it["branches"] if i in by_id]
        weak.append(it)
    weak.sort(key=lambda it: (-it["lost"], -it["bad"], it["label"]))

    # ---- targets: each branch overall, each section, and each branch's section
    tg = Targets(report)
    one = int(chosen) if chosen else None
    for r in rows:
        r.update(mark(r["avg"], tg.get(r["branch"].pk)))
    section_rows = sorted(
        ({"name": name, "pct": _q(s / m * 100), "grade": grade(_q(s / m * 100)),
          **mark(_q(s / m * 100), tg.get(one, name))} for name, (s, m) in sections.items() if m),
        key=lambda r: r["pct"])
    matrix = None
    if len(sections) > 1 and rows:
        cols = list(sections)
        matrix = {"cols": cols, "rows": []}
        for r in sorted(rows, key=lambda r: (r["branch"].order, r["branch"].name)):
            cells = []
            for name in cols:
                s, m = branch_sections.get((r["branch"].pk, name), (D0, D0))
                pct = _q(s / m * 100) if m else None
                cells.append({"name": name, "pct": pct, "grade": grade(pct),
                              **mark(pct, tg.get(r["branch"].pk, name))})
            matrix["rows"].append({"branch": r["branch"], "avg": r["avg"], "target": r["target"],
                                   "t_tone": r["t_tone"], "cells": cells})

    avg = _avg([v["pct"] for v in visits])
    prev_avg = _avg([v["pct"] for v in prev_visits])
    goal = mark(avg, tg.get(one))
    few, avg_visits = few_visits(rows, today)
    return {
        "preset": preset, "default_preset": default_preset(), "presets": PRESETS.items(), "start": start, "end": end, "today": today,
        "type": type_, "types": LOCATION_TYPES, "branch": chosen, "branch_choices": branch_choices, "branch_ids": ids,
        "report": report, "report_label": rtype(report).name,
        "by_chain": rtype(report).by_chain, "authors": authors,
        "tab_types": [t for t in report_types().values() if (not t.by_chain if kinds is None else t.key in kinds)],
        "kpi": {
            "avg": avg, "grade": grade(avg), "prev_avg": prev_avg,
            "delta": (avg - prev_avg) if (avg is not None and prev_avg is not None) else None,
            "visits": len(visits), "prev_visits": len(prev_visits),
            "visited": len(rows), "branches": len(branches),
            "below": sum(1 for r in rows if r["grade"] == "bad"),
            "recurring": status_counts["recurring"], "open": status_counts["open"],
            "improved": status_counts["improved"],
            **goal,
            "has_targets": bool(tg),
            "hit": sum(1 for r in rows if r["t_status"] == "hit"),
            "near": sum(1 for r in rows if r["t_status"] == "near"),
            "far": sum(1 for r in rows if r["t_status"] == "far"),
        },
        "rows": rows, "not_visited": not_visited,
        "trend": trend(visits, start, end),
        "weak": weak[:10], "sections": section_rows,
        "problems": problems[:12], "problems_total": len(problems),
        "matrix": matrix, "few_visits": few, "avg_visits": avg_visits,
        "company": company_problems(weak, len(rows)),
    }
