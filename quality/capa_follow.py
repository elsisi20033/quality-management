"""«متابعة الإجراءات التصحيحية» on the dashboard: for the reports of the dashboard's period and branches that needed a
corrective action, how people respond to them.

Each report that needed one is in one of these states (`report_state`):

- on_time / late: the branch manager (or whoever stands in) sent it before / after its deadline;
- missed: the last deadline passed and the report closed without one (`capa_missed`);
- superseded: a newer visit of the branch closed its items before anyone answered (see workflow/newer_visit.py);
- overdue: still waiting, and its deadline has passed;
- waiting: still waiting, and its deadline hasn't come yet.

The numbers are given for all the branches together, per branch and per branch manager. Whether the part shows on
the dashboard and how many rows its lists show are in «الإعدادات العامة» (`dash_capa`, `dash_capa_rows`)."""
from django.utils import timezone

from . import workflow
from .general import current as general_settings, grade
from .models import Evaluation

STATES = ("on_time", "late", "missed", "superseded", "overdue", "waiting")
# what is counted on each item (each problem's corrective action)
ITEM_KEYS = ("items", "written", "accepted", "disputed", "superseded_silent")


def _blank():
    return {**{k: 0 for k in STATES}, **{k: 0 for k in ITEM_KEYS}, "total": 0}


def capa_due(e, pol):
    """When the corrective action of `e` had to be sent: `capa_hours` after the report was approved."""
    return workflow.add_hours(e.approved_at, pol.capa_hours, pol)


def report_state(e, actions, due, now):
    """One of STATES for a report that needed a corrective action, or None when nothing was asked of anyone
    (closed with no answer and no newer visit: e.g. every item was taken out by an accepted objection)."""
    if e.capa_missed:
        return "missed"
    if e.capa_submitted_at:
        return "on_time" if e.capa_submitted_at <= due else "late"
    if e.status == "closed":
        return "superseded" if any(a.superseded for a in actions) else None
    return "overdue" if now > due else "waiting"


def _count_items(row, actions):
    """Adds the items of one report to `row`: how many were written, accepted, objected to, or closed by a newer
    visit while nobody had written anything."""
    for a in actions:
        if a.dispute == "accepted" and not a.line.problem:   # an accepted objection: no longer a problem
            continue
        written = bool(a.updated_at)
        row["items"] += 1
        row["written"] += written
        row["accepted"] += a.review == "accepted"
        row["disputed"] += bool(a.dispute)
        row["superseded_silent"] += bool(a.superseded) and not written


def _add(row, state, actions):
    row["total"] += 1
    row[state] += 1
    _count_items(row, actions)


def _rates(row):
    """Percentages of a row: answered (on time or late) and on time, out of the reports whose deadline has come;
    items written out of all items. None when there is nothing to count yet."""
    due = row["total"] - row["waiting"]
    answered = row["on_time"] + row["late"]
    row["due"], row["answered"] = due, answered
    row["closed_silent"] = row["missed"] + row["superseded"]
    row["open"] = row["waiting"] + row["overdue"]
    row["answer_pct"] = round(answered * 100 / due) if due else None
    row["on_time_pct"] = round(row["on_time"] * 100 / due) if due else None
    row["written_pct"] = round(row["written"] * 100 / row["items"]) if row["items"] else None
    row["answer_grade"] = grade(row["answer_pct"])
    row["on_time_grade"] = grade(row["on_time_pct"])
    return row


def _worst_first(row):
    return (row["on_time_pct"] is None, row["on_time_pct"] or 0, row["answer_pct"] or 0, -row["overdue"])


def reports(branch_ids, start, end, kind):
    """The approved reports of these branches and days that had at least one corrective action to write."""
    return (Evaluation.objects.filter(branch_id__in=branch_ids, kind=kind, date__gte=start, date__lte=end,
                                      approved_at__isnull=False, actions__isnull=False).distinct()
            .select_related("branch").prefetch_related("actions__line"))


def follow(branch_ids, start, end, kind, now=None):
    """The numbers of the dashboard's part, or None when this report has no corrective action (its approval or its
    «الإجراء التصحيحي» stage is switched off in «إعدادات الاعتماد»)."""
    if not workflow.active(kind):
        return None
    pol = workflow.policy(kind)
    if not pol.capa:
        return None
    now = now or timezone.now()
    total, branches, people = _blank(), {}, {}
    managers_of = {}   # branch id -> its branch managers (looked up once per branch)
    for e in reports(branch_ids, start, end, kind):
        actions = list(e.actions.all())
        state = report_state(e, actions, capa_due(e, pol), now)
        if state is None:
            continue
        _add(total, state, actions)
        b = branches.setdefault(e.branch_id, {**_blank(), "branch": e.branch})
        _add(b, state, actions)
        if e.branch_id not in managers_of:
            managers_of[e.branch_id] = workflow.branch_managers(e.branch, pol)
        for u in managers_of[e.branch_id]:
            p = people.setdefault(u.pk, {**_blank(), "name": workflow.user_label(u), "branches": []})
            if e.branch.name not in p["branches"]:
                p["branches"].append(e.branch.name)
            _add(p, state, actions)
    if not total["total"]:
        return {"empty": True}
    rows = general_settings().dash_capa_rows
    branch_rows = sorted((_rates(r) for r in branches.values()), key=_worst_first)
    people_rows = sorted((_rates(r) for r in people.values()), key=_worst_first)
    return {
        "empty": False, "total": _rates(total), "hours": pol.capa_hours,
        "branches": branch_rows[:rows], "branches_more": max(len(branch_rows) - rows, 0),
        "people": people_rows[:rows], "people_more": max(len(people_rows) - rows, 0),
    }
