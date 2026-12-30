"""The departments' part of the «الاعتماد» page (it used to be its own page, «بنود الإدارات»).

Two kinds of item wait on a department:

- «بند مسؤولية الإدارة» (owned/): an item the department answers for in the reports (e.g. delivery). It writes the
  corrective action and the quality manager accepts it or sends it back.
- «بند سببه تبع الإدارة» (causes/): an item of a branch's corrective action whose cause type belongs to the
  department. It answers and the item closes.

This file reads them for one person: what waits on them («مطلوب منك»), the numbers at the top, the list of every
item (with its filters), the department's month and the «لكل إدارة» table of the follow-up board."""
import datetime

from django.utils import timezone

from .. import workflow
from ..general import current as general
from ..models import CorrectiveAction, Department, DeptAction, Evaluation
from ..permissions import can, hide_unapproved, scope_reports

MOST_ROWS = 100   # the list of every item shows at most this many (the newest first)
LIST_STATES = [("open", "مستنية الإدارة"), ("sent", "مستنية مدير الجودة"), ("done", "اتقفلت")]


def _owned_due(a):
    from ..owned import deadline
    return deadline(a, workflow.policy(a.evaluation.kind))


def _cause_due(a):
    from ..causes.routing import deadline
    return deadline(a, workflow.policy(a.evaluation.kind))


def who(user):
    """(the id of this person's department or None, whether they see every department)."""
    from ..causes.inbox_page import own_department, sees_all
    return own_department(user), sees_all(user)


def shows_for(user):
    """Whether this person sees the departments' part of the page at all."""
    from ..causes.inbox_page import sees_all, sees_items_of
    return can(user, "dept_items.view") and (sees_all(user) or bool(sees_items_of(user)))


def _shown(user, picked=None):
    """The ids of the departments whose items to show: the `picked` one when this person may see it, else every one
    they see (None = no limit: whoever sees all the departments)."""
    from ..causes.inbox_page import sees_items_of, sees_all
    if sees_all(user):
        return {picked} if picked else None
    seen = sees_items_of(user)
    return {picked} if picked in seen else seen


def _of(rows, dept_ids):
    """`rows` of these departments only (all of them when `dept_ids` is None)."""
    return rows if dept_ids is None else rows.filter(dept_id__in=dept_ids)


def _owned(user):
    from ..causes import items_reaching
    qs = items_reaching(user, DeptAction.objects.filter(evaluation__deleted_at__isnull=True))
    return hide_unapproved(user, qs, "evaluation__").select_related(
        "dept", "line", "evaluation__branch", "sent_by", "reviewed_by")


def _causes(user):
    from ..causes import items_reaching
    qs = items_reaching(user, CorrectiveAction.objects.filter(dept__isnull=False, evaluation__deleted_at__isnull=True))
    return hide_unapproved(user, qs, "evaluation__").select_related(
        "dept", "cause_type", "line", "evaluation__branch", "dept_by")


def _row(kind, a, now, user, mine):
    """One item for the page: its kind, its deadline (while it waits on the department) and what this person may do
    (`mine`: the ids of the departments they answer for)."""
    if kind == "owned":
        due = _owned_due(a) if a.waiting_dept else None
        return {"kind": kind, "a": a, "due": due, "late": bool(due and due < now),
                "can_write": a.waiting_dept and can(user, "dept_items.edit") and a.dept_id in mine,
                "can_review": a.state == "sent" and workflow.may_review_dept(user, a)}
    due = _cause_due(a) if a.dept_at and not a.dept_done_at else None
    return {"kind": kind, "a": a, "due": due, "late": bool(due and due < now),
            "can_answer": not a.dept_done_at and can(user, "dept_items.edit") and a.dept_id in mine}


def _mark_openable(user, rows):
    """Says on each row whether this person may open its whole report («فتح التقرير»): a department's people often
    see only their own item, and the link would send them to a «not found» page."""
    ids = {r["a"].evaluation_id for r in rows}
    seen = set(scope_reports(user, Evaluation.objects.filter(pk__in=ids)).values_list("pk", flat=True))
    for r in rows:
        r["can_open"] = r["a"].evaluation_id in seen
    return rows


def waiting_on(user):
    """«مطلوب منك»: the items this person's department must answer, and the actions they may accept or reject."""
    from ..causes import open_items
    from ..causes.inbox_page import answers_items_of
    mine = answers_items_of(user)
    now = timezone.now()
    rows = []
    for a in _owned(user).filter(state__in=("open", "returned", "sent")).order_by("asked_at"):
        r = _row("owned", a, now, user, mine)
        if r["can_write"] or r["can_review"]:
            rows.append(r)
    if mine and can(user, "dept_items.edit"):
        for a in open_items().filter(pk__in=_causes(user).filter(dept_id__in=mine)).select_related(
                "dept", "cause_type", "line", "evaluation__branch").order_by("dept_at"):
            rows.append(_row("cause", a, now, user, mine))
    rows.sort(key=lambda r: (not r["late"], r["due"] or now))
    return _mark_openable(user, rows)


def items_in(user, state, picked=None):
    """The items this person may see in one state of LIST_STATES: (the ones a department answers for, the ones sent
    by their cause type). `picked`: the id of one department only."""
    shown = _shown(user, picked)
    owned, causes = _of(_owned(user), shown), _of(_causes(user), shown)
    if state == "open":
        return owned.filter(state__in=("open", "returned")), causes.filter(dept_done_at__isnull=True)
    if state == "sent":
        return owned.filter(state="sent"), causes.none()   # an answered cause item has no review
    return owned.filter(state="accepted"), causes.filter(dept_done_at__isnull=False)


def every_item(user, params):
    """The list of every item this person may see, with the filters of the page («بنود الإدارات»)."""
    from ..causes.inbox_page import answers_items_of, sees_items_of
    mine, (_, every) = answers_items_of(user), who(user)
    state = params.get("dstate") if params.get("dstate") in dict(LIST_STATES) else "open"
    picked = params.get("dept", "")
    # more than one department to choose from: every one, or a department and the ones under it
    choices = list(Department.working() if every else Department.in_order().filter(pk__in=sees_items_of(user)))
    choices = choices if every or len(choices) > 1 else []
    dept_id = int(picked) if choices and picked.isdigit() else None
    owned, causes = items_in(user, state, dept_id)
    now = timezone.now()
    rows = ([_row("owned", a, now, user, mine) for a in owned.order_by("-asked_at")[:MOST_ROWS]]
            + [_row("cause", a, now, user, mine) for a in causes.order_by("-dept_at")[:MOST_ROWS]])
    rows.sort(key=lambda r: r["a"].evaluation.date, reverse=True)
    return {"rows": _mark_openable(user, rows[:MOST_ROWS]), "state": state, "states": LIST_STATES, "dept_id": dept_id, "every": every,
            "choices": choices, "most": MOST_ROWS}


def _month_start():
    today = timezone.localdate()
    return timezone.make_aware(datetime.datetime.combine(today.replace(day=1), datetime.time.min))


def numbers(user):
    """The numbers at the top: waiting on the departments (late), sent back, waiting on the quality manager, and the
    share answered in time this month."""
    from ..causes import open_items
    from ..owned import open_actions
    now = timezone.now()
    shown = _shown(user)
    owned = _of(_owned(user), shown)
    causes = _of(open_items().filter(pk__in=_causes(user)), shown)
    waiting = open_actions().filter(pk__in=owned)
    waiting = list(waiting.select_related("evaluation"))
    causes = list(causes.select_related("evaluation"))
    late = sum(1 for a in waiting if _owned_due(a) < now) + sum(1 for a in causes if a.dept_at and _cause_due(a) < now)
    month = board(user, _month_start(), shown)
    return {"waiting": len(waiting) + len(causes), "late": late,
            "returned": sum(1 for a in waiting if a.state == "returned"),
            "sent": owned.filter(state="sent").count(),
            "pct": month["pct"], "goal": general().ontime_good, "month": month}


def _tally(row, done_at, due, now):
    row["total"] += 1
    if done_at:
        row["on_time" if done_at <= due else "late"] += 1
    elif now > due:
        row["open_late"] += 1
    else:
        row["waiting"] += 1


def board(user, since, dept_ids=None):
    """«لكل إدارة»: per department, the items sent to it since `since`: answered in time, late, still late, not due
    yet, sent back; and the share in time. {"rows": [...], "pct", "total", "on_time"} (all departments together)."""
    now = timezone.now()
    owned = _of(_owned(user), dept_ids).filter(asked_at__gte=since)
    causes = _of(_causes(user), dept_ids).filter(dept_at__gte=since)
    rows = {}

    def row(dept):
        return rows.setdefault(dept.pk, {"dept": dept, "total": 0, "on_time": 0, "late": 0, "open_late": 0,
                                         "waiting": 0, "returned": 0})
    for a in owned.select_related("evaluation"):
        r = row(a.dept)
        _tally(r, a.sent_at, _owned_due(a), now)
        r["returned"] += a.state == "returned"
    for a in causes.select_related("evaluation"):
        _tally(row(a.dept), a.dept_done_at, _cause_due(a), now)
    for r in rows.values():
        due = r["total"] - r["waiting"]
        r["pct"] = round(r["on_time"] * 100 / due) if due else None
    total = sum(r["total"] - r["waiting"] for r in rows.values())
    on_time = sum(r["on_time"] for r in rows.values())
    order = lambda r: (r["pct"] is None, r["pct"] if r["pct"] is not None else 0)  # noqa: E731  worst first
    return {"rows": sorted(rows.values(), key=order), "pct": round(on_time * 100 / total) if total else None,
            "total": sum(r["total"] for r in rows.values()), "on_time": on_time}


def part(user, params, sees_visits):
    """Everything the «الاعتماد» page shows of the departments for this person (None when they can't see any)."""
    if not shows_for(user):
        return None
    mine, every = who(user)
    return {
        "mine": waiting_on(user),
        "list": every_item(user, params),
        "numbers": numbers(user),
        "dept": Department.objects.filter(pk=mine).first() if mine else None,
        "only_dept": not sees_visits,   # a department's people: no visits on their page
        "sent": list(_of(_owned(user), _shown(user)).filter(state="sent").order_by("-sent_at")[:MOST_ROWS])
        if not every else [],
    }
