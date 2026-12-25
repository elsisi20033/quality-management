"""Each branch's level in the items a department answers for (e.g. «مستوى خدمة الدليفري» per branch), for the
department's board and the weekly report."""
from ..dashboard import _avg, grade, load_visits
from ..models import EvaluationLine
from .actions import open_actions


def branch_levels(dept, branches, start, end, hide=True, seen=None):
    """{"rows": [{"branch", "avg", "grade", "count", "open"}] (weakest first), "avg", "grade", "open"} for `dept`
    between `start` and `end` on `branches`; None when the department owns no item rated in that time.
    `seen`: only these report types (the ones the person may see); None = every type (the weekly report)."""
    ids = list(branches.values_list("pk", flat=True))
    kinds = set(EvaluationLine.objects.filter(
        department=dept, evaluation__branch_id__in=ids, evaluation__date__gte=start, evaluation__date__lte=end,
        evaluation__deleted_at__isnull=True).values_list("evaluation__kind", flat=True).distinct())
    if seen is not None:
        kinds &= set(seen)
    if not kinds:
        return None
    visits = [v for kind in sorted(kinds) for v in load_visits(ids, start, end, kind, hide, dept=dept.pk)]
    if not visits:   # nothing rated: only problems moved by claims (moved.py), or reports not approved yet
        return None
    waiting = {}
    for branch_id in open_actions().filter(
            dept=dept, evaluation__branch_id__in=ids, evaluation__kind__in=kinds).values_list(
            "evaluation__branch_id", flat=True):
        waiting[branch_id] = waiting.get(branch_id, 0) + 1
    names = dict(branches.values_list("pk", "name"))
    rows = []
    for branch_id in names:
        pcts = [v["pct"] for v in visits if v["branch"] == branch_id]
        if not pcts:
            continue
        avg = _avg(pcts)
        rows.append({"branch": names[branch_id], "avg": avg, "grade": grade(avg), "count": len(pcts),
                     "open": waiting.get(branch_id, 0)})
    rows.sort(key=lambda r: r["avg"])
    avg = _avg([v["pct"] for v in visits])
    return {"rows": rows, "avg": avg, "grade": grade(avg), "open": sum(waiting.values())}
