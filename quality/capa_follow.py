"""«متابعة الإجراءات التصحيحية» on the dashboard: for the reports of the dashboard's period and branches that needed a
corrective action, how people respond to them.

Each report that needed one is in one of these states (`report_state`):

- partial: some items were sent and the others closed with no action (workflow/ready_items.py);
- on_time / late: the branch manager (or whoever stands in) sent it before / after its deadline;
- missed: the last deadline passed and the report closed without one (`capa_missed`);
- superseded: a newer visit of the branch closed its items before anyone answered (see workflow/newer_visit.py);
- overdue: still waiting, and its deadline has passed;
- waiting: still waiting, and its deadline hasn't come yet.

«فعالية الإجراء» (`effect_pct`): of the actions done in closed reports that could be checked, how many held: the
item wasn't a problem again in the branch's next visit that rated it within «effect_days» days (in «إعدادات
الاعتماد»), and the supervisor didn't mark it «متنفذش» in a later visit (causes/verify.py).

The numbers are given for all the branches together and per branch, and per branch manager when asked for (the API
gives them, the dashboard shows the branches only). Whether the part shows on the dashboard and how many rows its
lists show are in «الإعدادات العامة» (`dash_capa`, `dash_capa_rows`)."""
import datetime

from django.utils import timezone

from . import workflow
from .general import current as general_settings, grade
from .models import Evaluation, EvaluationLine
from .permissions import unapproved_q

STATES = ("on_time", "late", "partial", "missed", "superseded", "overdue", "waiting")
# what is counted on each item (each problem's corrective action)
ITEM_KEYS = ("items", "written", "accepted", "disputed", "superseded_silent", "photos_late", "effect_checked", "effect_back")
# the parts of a row's coloured bar on the dashboard: (its colour class in capa-follow.css, its text, the counts in it)
BAR_PARTS = (("ok", "في الميعاد", ("on_time",)), ("late", "اتأخر أو جزء منه", ("late", "partial")),
             ("silent", "اتقفل من غير رد", ("missed", "superseded")), ("overdue", "مفتوح ومتأخر", ("overdue",)),
             ("waiting", "لسه في ميعاده", ("waiting",)))


def _blank():
    return {**{k: 0 for k in STATES}, **{k: 0 for k in ITEM_KEYS}, "total": 0, "missed_started": 0}


def capa_due(e, pol):
    """When the corrective action of `e` had to be sent: `capa_hours` after the report was approved."""
    return workflow.add_hours(e.approved_at, pol.capa_hours, pol)


def report_state(e, actions, due, now):
    """One of STATES for a report that needed a corrective action, or None when nothing was asked of anyone
    (closed with no answer and no newer visit: e.g. every item was taken out by an accepted objection)."""
    if e.capa_missed:
        return "missed"
    if any(a.unanswered for a in actions):
        return "partial"
    if e.capa_submitted_at:
        return "on_time" if e.capa_submitted_at <= due else "late"
    if e.status == "closed":
        if any(a.sent_at for a in actions):   # sent item by item, then a newer visit settled the rest
            return "partial"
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
        row["photos_late"] += a.photo_owed and a.due is not None and a.due < timezone.localdate()
        row["superseded_silent"] += bool(a.superseded) and not written


def _add(row, state, actions):
    row["total"] += 1
    row[state] += 1
    # closed without an action although something was written in it: not the same as a branch that wrote nothing
    row["missed_started"] += state == "missed" and any(a.updated_at for a in actions)
    _count_items(row, actions)


def _bar(row):
    """The row's coloured bar: how many of its reports are in each part, without the empty parts."""
    parts = [{"css": css, "label": label, "count": sum(row[s] for s in states)} for css, label, states in BAR_PARTS]
    return [p for p in parts if p["count"]]


def _rates(row):
    """Percentages of a row: answered (on time, late or some of it) and on time, out of the reports whose deadline has come;
    items written out of all items. None when there is nothing to count yet."""
    due = row["total"] - row["waiting"]
    answered = row["on_time"] + row["late"] + row["partial"]
    row["due"], row["answered"] = due, answered
    row["closed_silent"] = row["missed"] + row["superseded"]
    row["open"] = row["waiting"] + row["overdue"]
    row["answer_pct"] = round(answered * 100 / due) if due else None
    row["on_time_pct"] = round(row["on_time"] * 100 / due) if due else None
    row["written_pct"] = round(row["written"] * 100 / row["items"]) if row["items"] else None
    checked = row["effect_checked"]
    row["effect_pct"] = round((checked - row["effect_back"]) * 100 / checked) if checked else None
    row["effect_grade"] = grade(row["effect_pct"])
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


def done_actions(e, actions):
    """The actions of a closed report that were written and not sent back: the ones whose effect can be checked."""
    if e.status != "closed":
        return []
    return [a for a in actions if a.updated_at and not a.superseded and not a.unanswered and a.review != "rejected"
            and a.line.item_id and not (a.dispute == "accepted" and not a.line.problem)]


def later_ratings(checks, kind, days):
    """{(branch id, item id): [(date, problem) …]} of the visits after the checked reports, within `days` days."""
    if not checks:
        return {}
    first = min(e.date for e, _ in checks)
    last = max(e.date for e, _ in checks) + datetime.timedelta(days=days)
    rows = (EvaluationLine.objects.filter(evaluation__branch_id__in={e.branch_id for e, _ in checks},
                                          item_id__in={a.line.item_id for _, a in checks}, evaluation__kind=kind,
                                          evaluation__deleted_at__isnull=True, evaluation__date__gt=first,
                                          evaluation__date__lte=last)
            .exclude(unapproved_q("evaluation__"))   # a rating that may still change proves nothing
            .order_by("evaluation__date").values_list("evaluation__branch_id", "item_id", "evaluation__date",
                                                      "problem"))
    out = {}
    for branch_id, item_id, day, problem in rows:
        out.setdefault((branch_id, item_id), []).append((day, problem))
    return out


def came_back(e, a, later, days):
    """True when action `a` didn't hold, False when it held, None when it can't be told yet."""
    if a.verify == "not_done":
        return True
    until = e.date + datetime.timedelta(days=days)
    after = [problem for day, problem in later.get((e.branch_id, a.line.item_id), []) if e.date < day <= until]
    if after:
        return bool(after[0])
    return False if a.verify == "done" else None


def _add_effect(rows, e, a, later, days):
    back = came_back(e, a, later, days)
    if back is None:
        return
    for row in rows:
        row["effect_checked"] += 1
        row["effect_back"] += back


def follow(branch_ids, start, end, kind, now=None, with_people=False):
    """The numbers of the dashboard's part, or None when this report has no corrective action (its approval or its
    «الإجراء التصحيحي» stage is switched off in «إعدادات الاعتماد»). `with_people` adds the numbers per branch
    manager."""
    if not workflow.active(kind):
        return None
    pol = workflow.policy(kind)
    if not pol.capa:
        return None
    now = now or timezone.now()
    total, branches, people = _blank(), {}, {}
    managers_of = {}   # branch id -> its branch managers (looked up once per branch)
    checks = []        # (report, action, the rows it counts in) for «فعالية الإجراء»
    for e in reports(branch_ids, start, end, kind):
        actions = list(e.actions.all())
        state = report_state(e, actions, capa_due(e, pol), now)
        if state is None:
            continue
        _add(total, state, actions)
        b = branches.setdefault(e.branch_id, {**_blank(), "branch": e.branch})
        _add(b, state, actions)
        rows_of_e = [total, b]
        if e.branch_id not in managers_of:
            managers_of[e.branch_id] = workflow.branch_managers(e.branch, pol) if with_people else []
        for u in managers_of[e.branch_id]:
            p = people.setdefault(u.pk, {**_blank(), "name": workflow.user_label(u), "branches": []})
            if e.branch.name not in p["branches"]:
                p["branches"].append(e.branch.name)
            _add(p, state, actions)
            rows_of_e.append(p)
        checks += [(e, a, rows_of_e) for a in done_actions(e, actions)]
    later = later_ratings([(e, a) for e, a, _ in checks], kind, pol.effect_days)
    for e, a, rows_of_e in checks:
        _add_effect(rows_of_e, e, a, later, pol.effect_days)
    if not total["total"]:
        return {"empty": True}
    rows = general_settings().dash_capa_rows
    branch_rows = sorted((_rates(r) for r in branches.values()), key=_worst_first)
    people_rows = sorted((_rates(r) for r in people.values()), key=_worst_first)
    for row in branch_rows:
        row["bar"] = _bar(row)
    return {
        "empty": False, "total": _rates(total), "bar": _bar(total), "hours": pol.capa_hours,
        "effect_days": pol.effect_days,
        "branches": branch_rows[:rows], "branches_more": max(len(branch_rows) - rows, 0),
        "people": people_rows[:rows], "people_more": max(len(people_rows) - rows, 0),
    }
