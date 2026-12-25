"""«اللوحة» for the API: the numbers of the dashboard for one report, between two dates."""
from django.utils import timezone

from ..api import TYPE_LABELS, ApiError, _as_int, _report
from ..permissions import allowed_branches, branch_kinds_seen, unapproved_hidden
from .clean import DRAWING, clean
from .common import _range

# lists of the items' ids and places that only the page uses
SKIP = DRAWING | {"branches", "branch_id", "last_id"}


def _asked(user, kind, branch, location_type, start, end):
    """The page's own query for what was asked; ApiError when this person may not see it."""
    if kind not in branch_kinds_seen(user):
        raise ApiError(403, "not allowed: this report isn't on your dashboard")
    if location_type and location_type not in TYPE_LABELS:
        raise ApiError(400, f"'type' must be one of: {', '.join(TYPE_LABELS)}")
    params = {"report": kind, "type": location_type or ""}
    if (b := _as_int(branch, "branch")) is not None:
        wanted = allowed_branches(user).filter(active=True, pk=b)
        if location_type:
            wanted = wanted.filter(type=location_type)
        if not wanted.exists():
            raise ApiError(404, f"branch {b} not found")
        params["branch"] = str(b)
    if start or end:
        params |= {"p": "custom", "from": start and start.isoformat(), "to": end and end.isoformat()}
    return params


def _moved(group):
    """One department's list of the problems that claims moved to it (owned/moved.py)."""
    return {"department": group["dept"].name, "open": group["open"], "late": group["late"], "done": group["done"],
            "items": [{"item": r["name"], "branch": r["line"].evaluation.branch.name, "note": r["line"].note,
                       "evaluation_id": r["line"].evaluation_id, "date": r["line"].evaluation.date, "visits": r["visits"],
                       "claim_id": r["line"].claim_id, "state": r["claim"].state_label if r["claim"] else None,
                       "late": r["late"]} for r in group["rows"]]}


def data_dashboard(bqs, date_from=None, date_to=None, report=None, branch=None, location_type=None, user=None):
    """The dashboard of one report (default: quality, in the page's own period): the averages compared with the period
    before and the targets, the branches from the weakest, the trend, the weakest items and sections, and the branches
    not visited."""
    from .. import dashboard, owned
    kind = _report(report)
    hide = unapproved_hidden(user)
    params = _asked(user, kind, branch, location_type, *_range(date_from, date_to))
    d = dashboard.build(allowed_branches(user), params, timezone.localdate(), hide=hide, kinds=[kind])
    departments = owned.dashboard_parts(d, hide=hide)   # also puts each branch's level for them on its row
    moved = owned.dashboard_moved(d, user, hide=hide)
    kpi = clean(d["kpi"], SKIP - {"branches"})
    return {
        "from": d["start"], "to": d["end"], "report": kind, "report_label": d["report_label"], "totals": kpi,
        "branches": clean(d["rows"], SKIP), "not_visited": clean(d["not_visited"], SKIP),
        "few_visits": clean(d["few_visits"], SKIP), "trend": clean(d["trend"], SKIP),
        "weakest_items": clean(d["weak"], SKIP), "sections": clean(d["sections"], SKIP),
        "branch_sections": clean(d["matrix"]["rows"], SKIP) if d["matrix"] else [],
        "repeated_problems": clean(d["problems"], SKIP), "repeated_problems_total": d["problems_total"],
        "company_problems": clean(d["company"], SKIP), "departments": clean(departments, SKIP),
        "moved_items": [_moved(g) for g in moved],
        "meaning": {"prev_avg": "average of the period of the same length just before", "delta": "change in points",
                    "t_status": "against the target: hit / near / far", "t_gap": "points above (+) or under the target",
                    "lost": "points lost on the item", "owned": "the branch's level in another department's items",
                    "moved_items": "problems a claim moved from the branch to a department: to do, not rated"}}
