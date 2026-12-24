"""The items another department answers for (e.g. delivery) on «لوحة المتابعة».

The branch numbers on the dashboard already leave these items out (dashboard.load_visits). This file adds what the
department did in the same period, on the same branches and the same report:

- a number at the top per department («🛵 مستوى الدليفري»), with the change from the period before
- each branch's level for the department (weakest first) and its open / late actions
- the department's items that lose the most points
- a small mark of the department's level next to each branch in «ترتيب الفروع»

Nothing here is shown when no item of the report belongs to a department."""
import datetime

from ..dashboard import _avg, grade, load_visits, hides
from ..models import Branch, Department, EvaluationLine, Item
from ..permissions import unapproved_q
from .actions import open_actions

D0 = 0


def dashboard_parts(data, hide=False):
    """[{dept, avg, grade, prev_avg, delta, visits, open, late, rows, weak}] for the dashboard's report, period and
    branches (one entry per department with rated items in that time). Also puts each branch's level for each
    department on its row of «ترتيب الفروع» (row["owned"]). Empty list when there is nothing."""
    ids, report, start, end = data["branch_ids"], data["report"], data["start"], data["end"]
    if not ids:
        return []
    dept_ids = set(EvaluationLine.objects.filter(
        evaluation__branch_id__in=ids, evaluation__date__gte=start, evaluation__date__lte=end,
        evaluation__deleted_at__isnull=True, evaluation__kind=report, department__isnull=False,
    ).values_list("department_id", flat=True).distinct())
    if not dept_ids:
        return []
    names = dict(Branch.objects.filter(pk__in=ids).values_list("pk", "name"))
    span = (end - start).days + 1
    prev_end = start - datetime.timedelta(days=1)
    prev_start = prev_end - datetime.timedelta(days=span - 1)
    out = []
    for dept in Department.objects.filter(pk__in=dept_ids):
        visits = load_visits(ids, start, end, report, hide, dept=dept.pk)
        if not visits:
            continue
        prev = load_visits(ids, prev_start, prev_end, report, hide, dept=dept.pk)
        out.append(_one(dept, visits, prev, names, ids, report, hide))
    _mark_rows(data.get("rows") or [], out)
    return out


def _one(dept, visits, prev, names, ids, report, hide):
    """One department's numbers on the dashboard."""
    actions = open_actions().filter(dept=dept, evaluation__branch_id__in=ids, evaluation__kind=report)
    if hides(hide, report):   # a report sent back keeps its actions open
        actions = actions.exclude(unapproved_q("evaluation__"))
    waiting, late = {}, {}
    for branch_id, is_late in actions.values_list("evaluation__branch_id", "late_sent"):
        waiting[branch_id] = waiting.get(branch_id, 0) + 1
        if is_late:
            late[branch_id] = late.get(branch_id, 0) + 1
    avg = _avg([v["pct"] for v in visits])
    prev_avg = _avg([v["pct"] for v in prev])
    return {
        "dept": dept, "avg": avg, "grade": grade(avg), "prev_avg": prev_avg,
        "delta": (avg - prev_avg) if (avg is not None and prev_avg is not None) else None,
        "visits": len(visits), "open": sum(waiting.values()), "late": sum(late.values()),
        "rows": _branch_rows(visits, names, waiting, late),
        "weak": _weak_items(visits, names),
    }


def _branch_rows(visits, names, waiting, late):
    """Each branch's level for the department, weakest first."""
    per_branch = {}
    for v in visits:
        per_branch.setdefault(v["branch"], []).append(v["pct"])
    rows = []
    for branch_id, pcts in per_branch.items():
        avg = _avg(pcts)
        rows.append({"branch_id": branch_id, "branch": names.get(branch_id, ""), "avg": avg, "grade": grade(avg),
                     "count": len(pcts), "open": waiting.get(branch_id, 0), "late": late.get(branch_id, 0)})
    rows.sort(key=lambda r: (r["avg"], r["branch"]))
    return rows


def _weak_items(visits, names, limit=8):
    """The department's items that lost points, most points lost first, with the branches where they were a
    problem."""
    items = {}
    for v in visits:
        for line in v["lines"]:
            it = items.setdefault(line["key"], {"item_id": line["item_id"], "name": line["name"],
                                                "section": line["section"], "lost": D0, "bad": 0, "seen": 0,
                                                "branches": set()})
            it["seen"] += 1
            it["lost"] += line["max"] - line["score"]
            if line["problem"]:
                it["bad"] += 1
                it["branches"].add(v["branch"])
    short = dict(Item.objects.filter(pk__in=[it["item_id"] for it in items.values() if it["item_id"]])
                 .values_list("pk", "short_name"))
    weak = []
    for it in items.values():
        if not it["lost"]:
            continue
        it["label"] = short.get(it["item_id"]) or it["name"]
        it["branch_names"] = sorted(names[b] for b in it["branches"] if b in names)
        weak.append(it)
    weak.sort(key=lambda it: (-it["lost"], -it["bad"], it["label"]))
    return weak[:limit]


def _mark_rows(rows, parts):
    """Each row of «ترتيب الفروع» gets [{dept, avg, grade}]: its level for each department (when rated)."""
    for r in rows:
        r["owned"] = []
        for part in parts:
            for d in part["rows"]:
                if d["branch_id"] == r["branch"].pk:
                    r["owned"].append({"dept": part["dept"], "avg": d["avg"], "grade": d["grade"]})
