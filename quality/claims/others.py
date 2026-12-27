"""The other open items that wait on maintenance, from the reports, shown beside the claims so maintenance has all of a
branch's work in one place: the maintenance report's problems that aren't closed yet, the items the department answers
for (quality/owned/) and the ones sent to it because of their cause (quality/causes/)."""
from django.urls import reverse

from .. import causes, owned
from ..causes.inbox_page import seen_departments, sees_all
from ..models import ClaimSettings, CorrectiveAction, Evaluation, report_types
from ..permissions import allowed_branches, can, scope_reports

MOST = 50   # the list shows at most this many (the oldest first)
OPEN_STEPS = ("capa", "capa_ops", "capa_review", "capa_returned")   # approved, its corrective action isn't done yet


def _maintenance_kinds(dept):
    """The reports whose problems are maintenance's: the maintenance report, and any report of its department."""
    return [k for k, t in report_types().items() if k == "maintenance" or t.department_id == dept.pk]


def open_actions(user, branches):
    """[(the action, its page)]: every open item on maintenance that `user` may see in `branches` (their ids)."""
    dept = ClaimSettings.get().department
    if dept is None:
        return []
    join = ("line__maint_type", "evaluation__branch")
    seen = scope_reports(user, Evaluation.objects.filter(kind__in=_maintenance_kinds(dept), status__in=OPEN_STEPS,
                                                         branch__in=branches))
    found = [(a, reverse("capa", args=[a.evaluation_id])) for a in
             CorrectiveAction.objects.filter(evaluation__in=seen, superseded="").exclude(review="accepted")
             .select_related(*join)]
    if can(user, "dept_items.view") and (sees_all(user) or dept.pk in seen_departments(user)):
        inbox = reverse("approvals") + "?dstate=open#dept"
        sent = list(owned.open_actions().filter(dept=dept, evaluation__branch__in=branches).select_related(*join))
        sent += causes.open_items().filter(dept=dept, evaluation__branch__in=branches).select_related(*join)
        found += [(a, inbox) for a in sent]
    return found


def _row(action, url):
    e = action.evaluation
    return {"branch": e.branch, "date": e.date, "what": action.line.item_name, "note": action.line.note,
            "report": e.kind_label, "url": url,
            "maintenance_type": action.line.maint_type.name if action.line.maint_type else None}


def open_items(user, branch=None):
    """The open items on maintenance that `user` may see (of one branch, or of all their branches), oldest first."""
    branches = [branch.pk] if branch else list(allowed_branches(user).values_list("pk", flat=True))
    rows = [_row(action, url) for action, url in open_actions(user, branches)]
    return sorted(rows, key=lambda r: r["date"])[:MOST]
