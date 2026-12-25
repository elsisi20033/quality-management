"""«لوحة الشكاوى» for the API: the complaints of a period compared with the one before, and when they happen."""
from django.utils import timezone

from ..api import ApiError, _as_int
from ..models import Branch
from ..permissions import allowed_branches
from .clean import clean
from .common import _need, _range


def data_complaint_dashboard(bqs, date_from=None, date_to=None, branch=None, by=None, user=None):
    """The complaints dashboard (default: its own period). `by`: «order» or «complaint», the time the hours are counted
    by. Needs «الشكاوى: يشوف»."""
    from .. import dashboard
    from ..complaints.by_time import TIME_FIELDS
    from ..complaints.dashboard_page import numbers
    _need(user, "complaint.view")
    if by and by not in TIME_FIELDS:
        raise ApiError(400, "'by' must be one of: " + ", ".join(TIME_FIELDS))
    branches = list(allowed_branches(user, Branch.objects.filter(type="sales", active=True)))
    if (b := _as_int(branch, "branch")) is not None:
        branches = [x for x in branches if x.pk == b]
        if not branches:
            raise ApiError(404, f"branch {b} not found")
    start, end = _range(date_from, date_to)
    asked = {"p": "custom", "from": start and start.isoformat(), "to": end and end.isoformat()} if start or end else {}
    _, start, end = dashboard.period(asked, timezone.localdate())
    d = numbers(user, branches, start, end, by or "")
    return {
        "from": start, "to": end, "totals": clean(d["kpi"]),
        "stages": [{"stage": k, "label": label, "count": n} for k, label, n in d["stages"]],
        "branches": clean(d["rows"]), "branches_without_complaints": clean(d["quiet"]), "trend": clean(d["trend"]),
        "by_time": _times(d["by_time"]),
        **{name: clean(d[name]) for name in ("by_type", "by_cause", "by_root", "by_resp", "by_dept", "by_channel",
                                             "by_charge", "dept_cost", "drivers", "repeat")},
        "meaning": {"n": "complaints", "cost": "compensation paid", "by_charge": "who paid the compensation",
                    "dept_cost": "compensation of each responsible department", "change": "against the period before",
                    "branches": "without the complaints that couldn't be verified"}}


def _times(d):
    """When they happen, without the page's choices (None when there are no complaints)."""
    return clean({k: v for k, v in d.items() if k not in ("choices", "parts", "columns")}) if d else None
