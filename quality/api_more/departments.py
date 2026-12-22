"""The departments for the API: each one's numbers («لوحة الإدارة») and the items sent to it (their list
on «الاعتماد»)."""
from django.utils import timezone

from ..api import ApiError, _as_int, _branch, _user
from ..permissions import allowed_branches, can, sees_report, sees_unapproved
from .common import _need, _page, _range

ITEM_STATES = ("open", "sent", "done")


def _report_row(r):
    """One row of the department's board: a report type of its own, or the items it answers for in the branches."""
    return {"name": r["t"].name, "reports": r["count"], "average_percent": r["avg"], "grade": r["grade"],
            "target": r.get("target"), "target_status": r.get("t_status")}


def _department(dept, start, end, user, kinds, complaints):
    from ..department_board import summary
    s = summary(dept, start, end, allowed_branches(user).filter(active=True), kinds, complaints,
                hide=not sees_unapproved(user))
    owned = s["owned"]
    out = {"id": dept.pk, "name": dept.name, "under": dept.parent.name if dept.parent else None,
           "cost_line_only": dept.cost_only, "people": s["people"], "reports": [_report_row(r) for r in s["reports"]],
           "items_in_branch_reports": owned and {
               "average_percent": owned["avg"], "grade": owned["grade"], "actions_waiting": owned["open"],
               "branches": [{"branch": r["branch"], "average_percent": r["avg"], "grade": r["grade"],
                             "reports": r["count"], "actions_waiting": r["open"]} for r in owned["rows"]]}}
    if complaints is not None:
        out["complaints"], out["compensation"] = s["complaints"], s["compensation"]
    return out


def data_departments(bqs, date_from=None, date_to=None, user=None):
    """Each working department between two dates (default: this month so far): its reports against their targets, the
    items it answers for in the branches' reports, its complaints and people. Needs «لوحات الإدارات: يشوف»."""
    from ..complaints import scoped
    from ..models import Department, report_types
    _need(user, "departments.view")
    today = timezone.localdate()
    start, end = _range(date_from or today.replace(day=1), date_to or today)
    kinds = [k for k, t in report_types().items() if sees_report(user, t)]
    complaints = scoped(user) if can(user, "complaint.view") else None
    return {"from": start, "to": end, "results": [_department(d, start, end, user, kinds, complaints)
                                                  for d in Department.in_order().filter(active=True)]}


def _base(a, sent_for):
    """What both kinds of department items have in common."""
    return {"sent_for": sent_for, "department": a.dept.name, "evaluation_id": a.evaluation_id,
            "date": a.evaluation.date, "report": a.evaluation.kind, "branch": _branch(a.evaluation.branch),
            "item": a.line.item_name, "section": a.line.section, "rating": a.line.rating, "out_of": a.line.out_of,
            "note": a.line.note}


def _cause_item(a):
    """An item the branch manager's cause type sent to the department (quality/causes/)."""
    from .. import workflow
    from ..causes.routing import deadline
    return {**_base(a, "cause"), "state": "done" if a.dept_done_at else "open", "asked_at": a.dept_at,
            "deadline": deadline(a, workflow.policy(a.evaluation.kind)) if a.dept_at else None,
            "cause_type": a.cause_type.name if a.cause_type else None,
            "cause": a.dept_reason if a.mode == "dept" else a.cause, "put_by_branch": a.mode == "dept",
            "reply": a.dept_reply, "answered_by": _user(a.dept_by), "answered_at": a.dept_done_at}


def _owned_item(a):
    """An item the department answers for itself, e.g. delivery's (quality/owned/)."""
    from .. import workflow
    from ..owned import deadline
    return {**_base(a, "owned"), "state": a.state, "state_label": a.get_state_display(), "asked_at": a.asked_at,
            "deadline": deadline(a, workflow.policy(a.evaluation.kind)) if a.waiting_dept else None,
            "cause": a.cause, "immediate": a.immediate, "preventive": a.preventive, "owner": a.owner, "due": a.due,
            "answered_by": _user(a.sent_by), "answered_at": a.sent_at, "review_note": a.review_note,
            "reviewed_by": _user(a.reviewed_by), "reviewed_at": a.reviewed_at}


def data_department_items(bqs, state="open", department=None, limit=100, offset=0, user=None):
    """The problem items sent to a department, newest first: because of their cause type or the
    branch's choice («المشكلة تبع إدارة تانية»), or because the department
    answers for them. As on the page: a department's people see their own and the departments under it; whoever may open «إعدادات الاعتماد» sees
    every department's. Needs «بنود الإدارات: يشوف»."""
    from ..approval import dept_part
    _need(user, "dept_items.view")
    mine, every = dept_part.who(user)
    if not mine and not every:
        raise ApiError(403, "not allowed: your job is in no department")
    state = state or "open"
    if state not in ITEM_STATES:
        raise ApiError(400, "'state' must be one of: " + ", ".join(ITEM_STATES))
    dept_id = _as_int(department, "department")   # not one they may see: their own (and the ones under it)
    owned, causes = dept_part.items_in(user, state, dept_id)
    rows = [_owned_item(a) for a in owned] + [_cause_item(a) for a in causes]
    rows.sort(key=lambda r: r["asked_at"] or timezone.now(), reverse=True)
    limit, offset, page = _page(rows, limit, offset)
    return {"count": len(rows), "limit": limit, "offset": offset, "state": state, "results": page,
            "sent_for": {"cause": "the branch manager's cause type or choice sent it", "owned": "the department answers for it"}}
