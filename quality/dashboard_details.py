"""«التفاصيل» behind a number of the dashboard: a section, a branch's section or a recurring problem opens this page with
the items that lost points and the visits where it happened, each one a link to its report.

The numbers are read the same way as the dashboard's (dashboard.load_visits), so the percentage is the one pressed."""
from collections import OrderedDict
from urllib.parse import urlencode

from django.shortcuts import render
from django.utils import timezone

from .dashboard import D0, _q, grade, load_visits, period
from .insights import Targets, mark
from .labels import auto_short
from .models import LOCATION_TYPES, Item, any_report, rtype
from .permissions import allowed_branches, dashboard_scope, kinds_seen, unapproved_hidden

VISITS = 20   # the latest visits written under one item, so a year of all the branches still opens quickly


def same_view(data):
    """The dashboard's report, period and kind of branch as the start of a link («p=30&report=…&»)."""
    keep = {"p": data["preset"]}
    if data["preset"] == "custom":
        keep.update({"from": data["start"].isoformat(), "to": data["end"].isoformat()})
    if data["report"] != "quality":
        keep["report"] = data["report"]
    if data["type"]:
        keep["type"] = data["type"]
    return urlencode(keep) + "&"


def _items(visits, branches, section, key):
    """{item: its score, how often it was a problem, and the visits where it lost points}, the most lost first."""
    items = OrderedDict()
    for v in reversed(visits):   # the latest visit first
        for line in v["lines"]:
            if (section and line["section"] != section) or (key and str(line["key"]) != key):
                continue
            it = items.setdefault(line["key"], {"item_id": line["item_id"], "full": line["name"], "section": line["section"],
                                                "score": D0, "max": D0, "seen": 0, "bad": 0, "visits": []})
            it["score"] += line["score"]
            it["max"] += line["max"]
            it["seen"] += 1
            it["bad"] += bool(line["problem"])
            if line["score"] < line["max"]:
                it["visits"].append({"id": v["id"], "date": v["date"], "branch": branches[v["branch"]],
                                     "line": line["id"], "rating": line["rating"], "label": line["label"],
                                     "problem": line["problem"]})
    return sorted(items.values(), key=lambda it: (it["score"] - it["max"], it["full"]))


def dashboard_details(request):
    """The page. Its address: the dashboard's own choices, with `section`, `item` and `branch` (all optional)."""
    params, user = request.GET, request.user
    kinds = kinds_seen(user)
    report = any_report(params.get("report"))
    if report not in kinds:   # a report this person may not see: their first one, as on the dashboard
        report = kinds[0] if kinds else report
    preset, start, end = period(params, timezone.localdate())
    scope = allowed_branches(user).filter(active=True) if kinds else allowed_branches(user).none()
    type_ = params.get("type") if params.get("type") in dict(LOCATION_TYPES) else ""
    if type_:
        scope = scope.filter(type=type_)
    branches = {b.pk: b for b in scope}
    asked = params.get("branch", "")
    branch = branches.get(int(asked)) if asked.isdecimal() else None
    section, key = params.get("section", ""), params.get("item", "")

    visits = load_visits([branch.pk] if branch else list(branches), start, end, report, unapproved_hidden(user),
                         authors=dashboard_scope(user, report))
    items = _items(visits, branches, section, key)
    shorts = dict(Item.objects.filter(pk__in=[it["item_id"] for it in items if it["item_id"]])
                  .values_list("pk", "short_name"))
    for it in items:
        it["label"] = shorts.get(it["item_id"]) or auto_short(it["full"])
        it["pct"] = _q(it["score"] / it["max"] * 100) if it["max"] else None
        it["grade"] = grade(it["pct"])
        it["more"] = max(len(it["visits"]) - VISITS, 0)
        it["visits"] = it["visits"][:VISITS]
    most = sum((it["max"] for it in items), D0)
    pct = _q(sum((it["score"] for it in items), D0) / most * 100) if most else None
    target = None if key else Targets(report).get(branch.pk if branch else None, section)
    same = same_view({"preset": preset, "start": start, "end": end, "report": report, "type": type_})
    return render(request, "quality/dashboard/details.html", {
        "title": section or (items[0]["label"] if key and items else "كل البنود"), "branch": branch,
        "start": start, "end": end, "report_label": rtype(report).name, "visits": len(visits),
        "pct": pct, "grade": grade(pct), **mark(pct, target),
        "lost": [it for it in items if it["visits"]], "full": [it for it in items if not it["visits"]],
        "one": bool(key), "back": same + (f"branch={branch.pk}" if branch else "")})
