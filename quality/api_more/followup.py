"""Following up for the API: what waits in the approval, the reports still missing today, and how people respond to
the corrective actions."""
from django.utils import timezone

from ..api import _branch, _report, _user
from ..permissions import allowed_branches, branch_kinds_seen, can
from .common import _need, _range


def data_approvals(bqs, user=None):
    """«الاعتماد»: every report still open in the approval (`waiting_on_you`: its next step is yours), this month's
    numbers for the approvers, and the branches whose report due today isn't in yet (with «الفروع اللي لسه معملتش»).
    Needs «صفحة الاعتماد: يشوف»."""
    from ..approval.approvals_page import _approves, _month_stats, open_reports, waiting_on
    from ..reminders import due_today
    _need(user, "approvals.view")
    visits, open_ = open_reports(user)
    mine = {e.pk for e in waiting_on(user, open_)}
    out = {"count": len(open_), "waiting_on_you": len(mine), "results": [{
        "evaluation_id": e.pk, "date": e.date, "report": e.kind, "branch": _branch(e.branch),
        "created_by": _user(e.created_by), "status": e.status, "status_label": e.status_label,
        "deadline": e.deadline, "late": bool(e.deadline and e.deadline < timezone.now()),
        "waiting_on_you": e.pk in mine} for e in open_]}
    if _approves(user):
        out["this_month"] = _month_stats(visits)
    if can(user, "due_watch.view"):
        out["due_today"] = [{"report": r["t"].key, "report_label": r["t"].name, "due": r["due"], "late": r["late"],
                             "expected": r["expected"], "missing": [_branch(b) for b in r["missing"]]}
                            for r in due_today(user, allowed_branches(user).filter(active=True))]
    return out


def _follow_row(row):
    """A row of the follow-up without the page's colours and bar, and its branch as in the other answers."""
    out = {k: v for k, v in row.items() if not k.endswith("_grade") and k != "bar"}
    if "branch" in out:
        out["branch"] = _branch(out["branch"])
    return out


def data_action_followup(bqs, date_from=None, date_to=None, report=None, user=None):
    """«متابعة الإجراءات التصحيحية» between two dates (default: this month so far) for one report: answered on time,
    late, missed or still waiting, and how many actions held, in total, per branch and per branch manager. For who
    sees that board in the app: the approvers and the managers with jobs under theirs."""
    from .. import capa_follow
    from ..api import ApiError
    from ..approval import _sees_board
    kind = _report(report)
    if not _sees_board(user) or kind not in branch_kinds_seen(user):
        raise ApiError(403, "not allowed: the corrective-action follow-up of this report isn't shown to you")
    today = timezone.localdate()
    start, end = _range(date_from or today.replace(day=1), date_to or today)
    ids = list(allowed_branches(user).filter(active=True).values_list("pk", flat=True))
    data = capa_follow.follow(ids, start, end, kind, with_people=True)
    out = {"from": start, "to": end, "report": kind, "enabled": data is not None}
    if not data or data["empty"]:
        return {**out, "total": None, "branches": [], "people": []}
    return {**out, "answer_hours": data["hours"], "effect_days": data["effect_days"],
            "total": _follow_row(data["total"]), "branches": [_follow_row(r) for r in data["branches"]],
            "branches_more": data["branches_more"], "people": [_follow_row(r) for r in data["people"]],
            "people_more": data["people_more"],
            "meaning": {"overdue": "still waiting and late", "superseded": "a newer visit closed it unanswered",
                        "partial": "some items were sent, the others closed without an action",
                        "missed_started": "of the missed: something was written but never sent",
                        "photos_late": "actions whose fix date passed and the after-fix photo is still missing",
                        "effect_pct": "of the actions that could be checked, how many held"}}
