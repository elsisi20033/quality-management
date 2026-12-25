"""Which lines of a report are the branch's, the percentage of each department that owns items in it, and giving an
item its department (old reports follow too)."""
from decimal import Decimal

D0 = Decimal("0")


def branch_lines(lines):
    """The lines counted in the branch's percentage: those of no other department."""
    return [l for l in lines if not l.department_id]


def moved_count():
    """Do the problems a claim moved to a department («البلاغات») count in its percentage? A setting, off at first:
    only the problem moves, so the percentage would be made of faults alone. They are listed instead (moved.py)."""
    from ..models import ClaimSettings
    return ClaimSettings.get().moved_in_level


def in_level(line):
    """Is this line counted in its department's percentage?"""
    return bool(line.department_id) and (not line.claimed_at or moved_count())


def _pct(score, top):
    return (score / top * 100).quantize(Decimal("0.1")) if top else D0


def levels(lines):
    """Each department's percentage from its own lines: [{"dept", "score", "max", "pct", "problems",
    "claimed" (how many were reported before the visit: quality/claims/)}], by name."""
    per = {}
    for l in lines:
        if not in_level(l):
            continue
        row = per.setdefault(l.department_id, {"dept": l.department, "score": D0, "max": D0, "problems": 0,
                                              "claimed": 0})
        row["score"] += l.score
        row["max"] += l.max_score
        row["problems"] += 1 if l.problem else 0
        row["claimed"] += 1 if l.claimed_at else 0
    out = [{**r, "pct": _pct(r["score"], r["max"])} for r in per.values()]
    return sorted(out, key=lambda r: r["dept"].name)


def set_item_department(item, dept_id):
    """Gives `item` its department (None = the branch) and copies it onto every report line of the item, so the old
    reports' percentages follow the new setting too."""
    from ..models import EvaluationLine
    item.department_id = dept_id
    item.save(update_fields=["department"])
    # a line moved to maintenance by a claim (quality/claims/) stays with it
    EvaluationLine.objects.filter(item=item, claimed_at=None).exclude(department_id=dept_id).update(
        department_id=dept_id)


def report_levels(e, lines):
    """For a report's page: each department's percentage (levels) with how many of its corrective actions are
    still with it ("waiting"), with the quality manager ("sent") and accepted ("done")."""
    rows = levels(lines)
    if not rows:
        return rows
    counts = {}
    for dept_id, state in e.dept_actions.values_list("dept_id", "state"):
        key = {"open": "waiting", "returned": "waiting", "sent": "sent", "accepted": "done"}[state]
        counts.setdefault(dept_id, {"waiting": 0, "sent": 0, "done": 0})[key] += 1
    for r in rows:
        r.update(counts.get(r["dept"].pk, {"waiting": 0, "sent": 0, "done": 0}))
    return rows
