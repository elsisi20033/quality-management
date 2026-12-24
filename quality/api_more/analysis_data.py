"""The analysis pages for the API: «تحليل البنود», «القراءات», the targets, and how the visit plan is kept."""
import datetime

from django.utils import timezone

from ..api import TYPE_LABELS, ApiError, _as_int, _branch, _report, _user
from ..permissions import allowed_branches, branch_kinds_seen, can, unapproved_hidden
from .common import _need, _range


def _cells(names, cells):
    """One item's numbers per branch or per month, without the ones that have none."""
    return [{"name": n, "percent": c["pct"], "problems": c["bad"], "seen": c["seen"]}
            for n, c in zip(names, cells) if c["seen"]]


def data_item_analysis(bqs, date_from=None, date_to=None, report=None, location_type=None, user=None):
    """«تحليل البنود»: the items that fail most between two dates (default: the page's own period), each per branch
    and per month, and the problems found across many branches. Needs «التحليل: يشوف»."""
    from ..analysis import build
    _need(user, "analysis.view")
    kind = _report(report)
    if kind not in branch_kinds_seen(user):
        raise ApiError(403, "not allowed: this report isn't shown to you")
    if location_type and location_type not in TYPE_LABELS:
        raise ApiError(400, f"'type' must be one of: {', '.join(TYPE_LABELS)}")
    params = {"report": kind, "type": location_type or ""}
    start, end = _range(date_from, date_to)
    if start or end:
        params |= {"p": "custom", "from": start and start.isoformat(), "to": end and end.isoformat()}
    d = build(allowed_branches(user), params, timezone.localdate(), hide=unapproved_hidden(user), kinds=[kind])
    branches, months = [b.name for b in d["branches"]], [m["label"] for m in d["months"]]
    return {"from": d["start"], "to": d["end"], "report": kind, "reports_read": d["visits"],
            "items_seen": d["items_seen"], "items_with_problems": d["problem_items"],
            "top": [{"item_id": it["item_id"], "item": it["label"], "full_name": it["name"], "section": it["section"],
                     "percent": it["pct"], "grade": it["grade"], "problems": it["all"]["bad"],
                     "seen": it["all"]["seen"], "fail_rate": it["fail_rate"],
                     "by_branch": _cells(branches, it["cells"]), "by_month": _cells(months, it["trend"])}
                    for it in d["top"]],
            "company_problems": [{"item": c["label"], "section": c["section"], "branches": c["branch_names"],
                                  "fail_rate": c["fail_rate"], "advice": c["advice"], "why": c["advice_why"]}
                                 for c in d["company"]]}


def data_readings(bqs, item=None, date_from=None, date_to=None, user=None):
    """«القراءات»: the numbers typed for a reading item (e.g. a fridge's temperature) against its allowed range,
    newest first (default: the first item, the last 30 days). Needs «التحليل: يشوف»."""
    from ..readings import in_range, measured_items, reading_lines
    _need(user, "analysis.view")
    items = measured_items(user)
    wanted = _as_int(item, "item")
    chosen = next((i for i in items if i.pk == wanted), None) if wanted is not None else next(iter(items), None)
    if wanted is not None and chosen is None:
        raise ApiError(404, f"reading item {wanted} not found")
    end = timezone.localdate()
    start, end = _range(date_from or end - datetime.timedelta(days=29), date_to or end)
    lines = list(reversed(reading_lines(user, chosen, start, end))) if chosen else []
    rows = [{"evaluation_id": l.evaluation_id, "date": l.evaluation.date, "night": l.evaluation.night,
             "branch": _branch(l.evaluation.branch), "value": l.value, "min": l.min_value, "max": l.max_value,
             "unit": l.unit, "in_range": in_range(l), "by": _user(l.evaluation.created_by)} for l in lines]
    return {"items": [{"id": i.pk, "name": i.label, "report": i.kind, "min": i.min_value, "max": i.max_value,
                       "unit": i.unit} for i in items],
            "item_id": chosen.pk if chosen else None, "from": start, "to": end, "count": len(rows),
            "out_of_range": sum(not r["in_range"] for r in rows), "results": rows}


def data_targets(bqs, report=None, user=None):
    """The targets set for one report: a row with no branch counts for every branch, one with no section is the
    report's total; the most specific one counts. Needs «أهداف الفروع والأقسام: يشوف»."""
    from ..general import current as general
    from ..models import Target
    _need(user, "targets.view")
    kind = _report(report)
    return {"report": kind, "near_points": general().target_near, "results": [
        {"branch": _branch(t.branch) if t.branch else None, "section": t.section or None, "percent": t.percent}
        for t in Target.objects.filter(kind=kind).select_related("branch").order_by("branch__order", "section")]}


def data_plan_followup(bqs, user=None):
    """How well each person kept to the visit plan over the days of «الإعدادات العامة», and, for whoever plans, the
    branches that need a visit most and why. Needs «خطة الزيارات: يشوف»."""
    from ..general import current as general
    from ..insights import plan_compliance
    from ..models import Branch
    from ..plan_priority import needs_visit
    from ..plans import plannable
    _need(user, "plan.view")
    people = plannable(user) if can(user, "plan.edit") or can(user, "plan.delete") else []
    today, days = timezone.localdate(), general().plan_days
    kept = plan_compliance(today - datetime.timedelta(days=days - 1), today, today, people or [user])
    numbers = lambda r: {k: r[k] for k in ("planned", "done", "on_day", "missed", "left", "pct")}
    out = {"days": days, "from": kept["start"], "to": kept["end"], "total": numbers(kept["total"]),
           "people": [{"user_id": r["u"].pk, "name": _user(r["u"]), **numbers(r),
                       "missed_visits": [{"date": p.date, "branch": p.branch.name, "report": p.kind}
                                         for p in r["missed_list"]]} for r in kept["rows"]]}
    if people:
        branches = allowed_branches(user, Branch.objects.filter(active=True))
        out["needs_visit"] = [{"branch": _branch(r["branch"]), "score": r["score"], "why": r["why"],
                               "last_visit": r["last"]} for r in needs_visit(branches, today, user)]
    return out
