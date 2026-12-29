"""«بنود محوّلة للإدارات»: the problems a claim («البلاغات») moved from the branch to a department (maintenance,
purchasing, the warehouse …), as a list of things to do.

These lines are different from the items a department always answers for (e.g. delivery, rated in every visit): only the
problem moves, so a percentage made of them would always look bad («الصيانة 0%» from one line). They take no points from
the branch and give the department no percentage (common.in_level); they are listed here with where their claim has got to."""
from django.db.models import Q

from ..models import EvaluationLine

DONE = ("closed", "rejected")   # nobody has to do anything about such a claim


def moved_lines(branch_ids, start, end, kinds, hide=False, dept=None):
    """The moved lines of the reports of `kinds` between two dates, newest visit first. `hide` as in
    dashboard.load_visits; `dept`: only what went to that department."""
    from ..dashboard import hides
    from ..permissions import unapproved_q
    rows = EvaluationLine.objects.filter(
        claimed_at__isnull=False, department__isnull=False, evaluation__branch_id__in=branch_ids,
        evaluation__date__gte=start, evaluation__date__lte=end, evaluation__deleted_at__isnull=True,
        evaluation__kind__in=kinds)
    if dept is not None:
        rows = rows.filter(department=dept)
    hidden = [kind for kind in kinds if hides(hide, kind)]
    if hidden:
        rows = rows.exclude(unapproved_q("evaluation__") & Q(evaluation__kind__in=hidden))
    return rows.select_related("department", "item", "claim__dept", "evaluation__branch").order_by(
        "-evaluation__date", "-pk")


def _name(line):
    return (line.item.short_name if line.item else "") or line.item_name


def moved_items(lines, user):
    """[{"dept", "open", "late", "done", "rows"}] by department, from the moved ones of `lines` (newest first).

    A claim found again in several visits is one row, with how many visits it was seen in. The open ones come first.
    `may_open`: `user` may open the claim's page."""
    lines = [l for l in lines if l.claimed_at and l.department_id]
    if not lines:
        return []
    from ..claims import visible
    seen = set(visible(user).filter(pk__in={l.claim_id for l in lines if l.claim_id}).values_list("pk", flat=True))
    rows = {}
    for l in lines:
        # a line whose claim was deleted since stands by itself
        key = (l.department_id, l.claim_id or f"line {l.pk}")
        if key in rows:
            rows[key]["reports"].add(l.evaluation_id)
            rows[key]["names"].append(_name(l))
            continue
        claim = l.claim
        rows[key] = {
            "line": l, "dept": l.department, "claim": claim, "reports": {l.evaluation_id}, "may_open": l.claim_id in seen,
            "names": [_name(l)],
            "open": claim is not None and claim.state not in DONE, "late": claim is not None and claim.late}
    groups = {}
    for row in rows.values():
        row["visits"], row["name"] = len(row["reports"]), "، ".join(dict.fromkeys(row["names"]))   # each item once
        g = groups.setdefault(row["dept"].pk, {"dept": row["dept"], "open": 0, "late": 0, "done": 0, "rows": []})
        g["open" if row["open"] else "done"] += 1
        g["late"] += row["late"]
        g["rows"].append(row)
    for g in groups.values():
        g["rows"].sort(key=lambda r: (not r["open"], not r["late"]))   # the same order otherwise: newest first
    return sorted(groups.values(), key=lambda g: (-g["open"], g["dept"].name))


def dashboard_moved(data, user, hide=False):
    """The list for «لوحة المتابعة»: its report, period and branches."""
    return moved_items(moved_lines(data["branch_ids"], data["start"], data["end"], [data["report"]], hide), user)
