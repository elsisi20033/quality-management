"""Visit report: scores per visit, problems (items rated 0/1), whether they improved or recurred."""
from collections import OrderedDict
from decimal import Decimal

from .general import current as general
from .labels import auto_short

STATUS = {
    "recurring": ("متكررة", "bad"),    # problem in 2+ visits and still there in the last one
    "open": ("مفتوحة", "mid"),          # problem in the last visit only (first time seen)
    "improved": ("اتحلّت", "good"),     # was a problem, compliant (2) in the last visit
}
STATUS_ORDER = {"recurring": 0, "open": 1, "improved": 2}
D0 = Decimal("0")


def problem_status(flags):
    """Whether one item was a problem in each of a branch's visits, oldest first (None = not rated in that visit;
    a problem = rated with an option marked «problem», e.g. 0 or 1 of 2). None if it was never a problem;
    else recurring / open / improved."""
    rated = [f for f in flags if f is not None]
    bad = sum(1 for f in rated if f)
    if not bad:
        return None
    if not rated[-1]:
        return "improved"
    return "recurring" if bad >= 2 else "open"


def _pct(score, max_total):
    return (score / max_total * 100).quantize(Decimal("0.1")) if max_total else D0


def _label(line):
    item = line.item
    return item.label if item else auto_short(line.item_name)


def branch_report(branch, evaluations):
    """evaluations: this branch's evaluations in the period (lines+items prefetched)."""
    visits = []
    for e in sorted(evaluations, key=lambda e: e.date):
        # the branch's items only: another department's (quality/owned/) aren't counted against the branch
        lines = [l for l in e.lines.all() if not l.department_id]
        score = sum((l.score for l in lines), D0)
        max_total = sum((l.max_score for l in lines), D0)
        visits.append({
            "e": e, "date": e.date, "lines": lines, "score": score, "max": max_total, "pct": _pct(score, max_total),
            "by": (e.created_by.first_name or e.created_by.username) if e.created_by else "—",
            "problems": sum(1 for l in lines if l.problem),
            "zeros": sum(1 for l in lines if l.rating == 0),
        })
    n = len(visits)

    # sections: first vs last visit
    def section_pcts(v):
        acc = OrderedDict()
        for l in v["lines"]:
            s, m = acc.get(l.section or "بدون قسم", (D0, D0))
            acc[l.section or "بدون قسم"] = (s + l.score, m + l.max_score)
        return OrderedDict((k, _pct(s, m)) for k, (s, m) in acc.items())

    sections = []
    if visits:
        first, last = section_pcts(visits[0]), section_pcts(visits[-1])
        for name in list(OrderedDict.fromkeys(list(first) + list(last))):
            f, l_ = first.get(name), last.get(name)
            sections.append({"name": name, "first": f, "last": l_,
                             "delta": (l_ - f) if (n > 1 and f is not None and l_ is not None) else None})

    # problems: every item that was rated 0/1 at least once
    track = OrderedDict()
    for i, v in enumerate(visits):
        for l in v["lines"]:
            key = l.item_id or l.item_name
            t = track.setdefault(key, {"label": _label(l), "full": l.item_name, "section": l.section,
                                       "trail": [None] * n, "flags": [None] * n, "cells": [None] * n,
                                       "notes": [], "photos": []})
            t["trail"][i] = l.rating
            t["flags"][i] = l.problem
            t["cells"][i] = {"rating": l.rating, "tone": l.tone, "label": l.label}
            if l.problem and l.note:
                t["notes"].append((v["date"], l.note))
            if l.problem:
                for ph in l.photos.all():
                    t["photos"].append({"photo": ph, "date": v["date"], "rating": l.rating, "note": l.note,
                                        "label": l.label, "tone": l.tone})
    problems = []
    for t in track.values():
        rated = [(i, r) for i, r in enumerate(t["trail"]) if r is not None]
        bad = [f for f in t["flags"] if f]
        status = problem_status(t["flags"])
        if status is None:
            continue
        last_rating = rated[-1][1]
        problems.append({
            **t, "times": len(bad), "seen": len(rated), "last": last_rating, "status": status,
            "status_label": STATUS[status][0], "status_tone": STATUS[status][1],
            "zeros": sum(1 for _, r in rated if r == 0),
            "last_note": t["notes"][-1][1] if t["notes"] else "",
        })
    problems.sort(key=lambda p: (STATUS_ORDER[p["status"]], -p["times"], -p["zeros"], p["label"]))
    for p in problems:
        p["photos"] = p["photos"][-general().photos_report:]  # most recent ones («الإعدادات العامة»)

    pcts = [v["pct"] for v in visits]
    summary = {
        "visits": n,
        "avg": (sum(pcts, D0) / n).quantize(Decimal("0.1")) if n else None,
        "first": pcts[0] if n else None,
        "last": pcts[-1] if n else None,
        "delta": (pcts[-1] - pcts[0]) if n > 1 else None,
        "best": max(visits, key=lambda v: v["pct"]) if n else None,
        "worst": min(visits, key=lambda v: v["pct"]) if n else None,
        "recurring": [p for p in problems if p["status"] == "recurring"],
        "open": [p for p in problems if p["status"] == "open"],
        "improved": [p for p in problems if p["status"] == "improved"],
    }
    return {"branch": branch, "visits": visits, "sections": sections, "problems": problems, "s": summary,
            "photo_problems": [p for p in problems if p["photos"]]}


def build(evaluations, branches):
    """evaluations already filtered by period/branch/permissions."""
    by_branch = OrderedDict((b.pk, []) for b in branches)
    for e in evaluations:
        by_branch.setdefault(e.branch_id, []).append(e)
    reports = [branch_report(b, by_branch.get(b.pk, [])) for b in branches if by_branch.get(b.pk)]
    total = sum(r["s"]["visits"] for r in reports)
    all_pcts = [v["pct"] for r in reports for v in r["visits"]]
    # problems that show up in more than one branch
    cross = {}
    for r in reports:
        for p in r["problems"]:
            if p["status"] != "improved":
                c = cross.setdefault(p["label"], {"label": p["label"], "branches": [], "times": 0})
                c["branches"].append(r["branch"].name)
                c["times"] += p["times"]
    cross = sorted((c for c in cross.values() if len(c["branches"]) > 1),
                   key=lambda c: (-len(c["branches"]), -c["times"]))
    return {
        "reports": reports, "total_visits": total,
        "avg": (sum(all_pcts, D0) / len(all_pcts)).quantize(Decimal("0.1")) if all_pcts else None,
        "cross": cross[:8],
    }
