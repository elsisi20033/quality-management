"""«إيه اللي اتغيّر» at the top of a report: the problems of the branch's report before it that are fixed now, the ones
still there, and the new ones, with both scores."""
from ..general import current as general
from .reports import item_finder, report_before

# (key, what is written under the number, its colour)
GROUPS = [("fixed", "اتحلّت", "good"), ("still", "لسه موجودة", "mid"), ("new", "جديدة", "bad")]


def changes(user, e, lines):
    """What the card on report `e` shows (`lines`: its lines, already read). None when it is switched off, when the
    report is deleted, or when there is no report before it."""
    if not general().easy_changes or e.deleted_at:
        return None
    before = report_before(user, e.branch_id, e.kind, e.date, e.night, e.pk)
    if before is None:
        return None
    old_lines = list(before.lines.all())
    rows, rated = _sort(lines, old_lines)
    not_rated = [old for old in old_lines if old.problem and old.pk not in rated]
    return {"before": before, "percent": before.totals()[2], "not_rated": len(not_rated),
            "groups": [{"key": key, "label": label, "tone": tone, "rows": rows[key]} for key, label, tone in GROUPS],
            "any": any(rows.values())}


def _sort(lines, old_lines):
    """({"fixed": [...], "still": [...], "new": [...]}, the numbers of the old lines that were rated again)."""
    find = item_finder(old_lines)
    rows, rated = {key: [] for key, _, _ in GROUPS}, set()
    for line in lines:
        old = find(line.item_id, line.section, line.item_name)
        if old:
            rated.add(old.pk)
        was_problem = bool(old and old.problem)
        if line.problem:
            rows["still" if was_problem else "new"].append({"line": line, "old": old})
        elif was_problem:
            rows["fixed"].append({"line": line, "old": old})
    return rows, rated
