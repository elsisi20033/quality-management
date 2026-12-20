"""«تحليل البنود»: which items fail most across the chain, how the branches compare on each item, and how each item
moved month by month. Same numbers as the dashboard: an item's percentage is its score / its max score over the
reports in the period, a «problem» is a rating marked as one in its scale; only the branches the user may see."""
import datetime
from collections import OrderedDict
from decimal import Decimal

from django.shortcuts import render
from django.utils import timezone

from .dashboard import AR_MONTHS_SHORT, _parse, _q, grade, load_visits, trend_chart
from .general import current as general
from .insights import company_problems
from .labels import auto_short
from .models import LOCATION_TYPES, Item, report_of, report_types, rtype
from django.core.exceptions import PermissionDenied

from .permissions import allowed_branches, branch_kinds_seen, can, sees_unapproved

D0 = Decimal("0")
PRESETS = OrderedDict([("90", "آخر 3 شهور"), ("180", "آخر 6 شهور"), ("365", "آخر سنة"), ("year", "السنة دي"),
                       ("custom", "فترة محددة")])


def default_preset():
    """The period the page opens on («الإعدادات العامة»; one that's no longer offered falls back to 6 months)."""
    p = general().analysis_period
    return p if p in PRESETS and p != "custom" else "180"


def period(params, today):
    default = default_preset()
    preset = params.get("p") if params.get("p") in PRESETS else default
    if preset == "custom":
        start, end = _parse(params.get("from")), _parse(params.get("to"))
        if start or end:
            start, end = start or end, end or today
            return preset, min(start, end), max(start, end)
        preset = default
    if preset == "year":
        return preset, today.replace(month=1, day=1), today
    return preset, today - datetime.timedelta(days=int(preset) - 1), today


def months(start, end):
    out = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        label = AR_MONTHS_SHORT[m - 1] + (f" {y % 100:02d}" if start.year != end.year else "")
        out.append({"key": (y, m), "label": label})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _acc():
    return {"seen": 0, "bad": 0, "score": D0, "max": D0}


def _add(acc, line):
    acc["seen"] += 1
    acc["score"] += line["score"]
    acc["max"] += line["max"]
    if line["problem"]:
        acc["bad"] += 1


def _pct(acc):
    return _q(acc["score"] / acc["max"] * 100) if acc and acc["max"] else None


def build(branches_qs, params, today, hide=False, kinds=None):
    preset, start, end = period(params, today)
    type_ = params.get("type") if params.get("type") in dict(LOCATION_TYPES) else ""
    branches = list(branches_qs.filter(active=True))
    if type_:
        branches = [b for b in branches if b.type == type_]
    by_id = {b.pk: b for b in branches}
    report = report_of(params.get("report"))
    if kinds is not None and report not in kinds:   # a report this person may not see: their first one
        report = kinds[0] if kinds else report
    visits = load_visits(list(by_id), start, end, report, hide)

    items = OrderedDict()
    for v in visits:
        month = (v["date"].year, v["date"].month)
        for l in v["lines"]:
            it = items.setdefault(str(l["key"]), {"key": str(l["key"]), "item_id": l["item_id"], "name": l["name"],
                                                  "section": l["section"], "all": _acc(), "branch": {},
                                                  "month": {}})
            _add(it["all"], l)
            _add(it["branch"].setdefault(v["branch"], _acc()), l)
            _add(it["month"].setdefault(month, _acc()), l)
    shorts = dict(Item.objects.filter(pk__in=[it["item_id"] for it in items.values() if it["item_id"]])
                  .values_list("pk", "short_name"))
    for it in items.values():
        it["label"] = shorts.get(it["item_id"]) or auto_short(it["name"])
        a = it["all"]
        it["pct"] = _pct(a)
        it["grade"] = grade(it["pct"])
        it["fail_rate"] = round(a["bad"] * 100 / a["seen"]) if a["seen"] else 0
        it["bad_branches"] = sum(1 for acc in it["branch"].values() if acc["bad"])

    top = sorted((it for it in items.values() if it["all"]["bad"]),
                 key=lambda it: (-it["all"]["bad"], -it["fail_rate"], it["label"]))[:general().analysis_top]
    # months from the first one with a report (a long period on a new report isn't a row of dashes)
    first = min((v["date"] for v in visits), default=start)
    month_cols = months(max(start, first.replace(day=1)), end)
    seen_branches = [b for b in branches if any(b.pk in it["branch"] for it in items.values())]
    for it in top:
        it["cells"] = [_cell(it["branch"].get(b.pk)) for b in seen_branches]
        it["trend"] = [_cell(it["month"].get(m["key"])) for m in month_cols]

    company = company_problems(
        [{"key": it["key"], "label": it["label"], "full": it["name"], "section": it["section"],
          "seen": it["all"]["seen"], "bad": it["all"]["bad"], "fail_rate": it["fail_rate"],
          "branch_names": [by_id[b].name for b, acc in it["branch"].items() if acc["bad"] and b in by_id]}
         for it in items.values() if it["all"]["bad"]], len(seen_branches))

    chosen = params.get("item") or ""
    sel = items.get(chosen) or (top[0] if top else None)
    compare, chart = [], None
    if sel:
        for b in seen_branches:
            acc = sel["branch"].get(b.pk)
            if acc:
                compare.append({"branch": b, **_cell(acc)})
        compare.sort(key=lambda r: (r["pct"] if r["pct"] is not None else 999, -r["bad"], r["branch"].name))
        buckets = [{"label": m["label"], "avg": _pct(sel["month"].get(m["key"])),
                    "n": (sel["month"].get(m["key"]) or {}).get("seen", 0)} for m in month_cols]
        chart = trend_chart(buckets)
        sel["months"] = buckets

    return {
        "preset": preset, "presets": PRESETS.items(), "default_preset": default_preset(), "start": start, "end": end,
        "type": type_, "types": LOCATION_TYPES, "report": report, "report_label": rtype(report).name,
        "tab_types": [t for t in report_types().values() if not t.by_chain and (kinds is None or t.key in kinds)],
        "visits": len(visits), "items_seen": len(items), "problem_items": sum(1 for it in items.values()
                                                                               if it["all"]["bad"]),
        "top": top, "branches": seen_branches, "months": month_cols, "sel": sel, "compare": compare, "chart": chart,
        "all_items": sorted(items.values(), key=lambda it: (it["section"], it["label"])),
        "checklist": rtype(report).checklist, "company": company,
    }


def _cell(acc):
    if not acc:
        return {"pct": None, "grade": None, "bad": 0, "seen": 0}
    pct = _pct(acc)
    return {"pct": pct, "grade": grade(pct), "bad": acc["bad"], "seen": acc["seen"]}


def analysis(request):
    if not can(request.user, "analysis.view"):
        raise PermissionDenied
    kinds = branch_kinds_seen(request.user)
    branches = allowed_branches(request.user) if kinds else allowed_branches(request.user).none()
    data = build(branches, request.GET, timezone.localdate(), hide=not sees_unapproved(request.user), kinds=kinds)
    return render(request, "quality/analysis.html", data)
