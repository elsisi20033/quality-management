"""The open work of the app and who has to do each piece: the reports in the approval, the claims («البلاغات») and the
items sent to a department. System admins are left out: they can do everything, so nothing waits on them."""
from ..models import OPEN_STATUSES, Claim, Evaluation
from ..permissions import can, role_of


class Task:
    """One piece of work: its kind (the field of AbsentPerson that counts it), whether it is late, and the ids of the
    people who have to do it (any one of them is enough)."""

    def __init__(self, kind, late):
        self.kind, self.late, self.people = kind, late, set()


def _report_people(e):
    """Who has to do the next step of report `e`."""
    from .. import workflow
    pol = workflow.policy(e.kind)
    if e.status in ("capa", "capa_returned"):
        return workflow.capa_writers(e.branch, pol, e)
    if e.status == "capa_ops":
        return workflow.ops_reviewers(e, pol)
    if e.status == "returned":
        return [e.created_by] if e.created_by else []
    return workflow.approvers(e.branch, pol, e)


def _reports(now):
    open_ = Evaluation.objects.filter(status__in=OPEN_STATUSES).select_related("branch", "created_by__profile")
    for e in open_:
        task = Task("reports", bool(e.deadline and e.deadline < now))
        task.people = {u.pk for u in _report_people(e) if role_of(u) != "admin"}
        yield task


def _claims(users):
    """The claims waiting for a department's answer or for an approval."""
    from ..causes.inbox_page import own_department
    from ..claims.common import workable
    from ..claims.who_agrees import approvers
    tasks = {}
    for user in users:
        if can(user, "claim_work.edit") and own_department(user):
            for c in workable(user).filter(state__in=Claim.WITH_DEPT):
                tasks.setdefault(c.pk, Task("claims", c.late)).people.add(user.pk)
    for c in Claim.objects.filter(state="approve").select_related("branch"):
        task = tasks[c.pk] = Task("claims", c.late)
        task.people = {u.pk for u in approvers(c) if role_of(u) != "admin"}
    return tasks.values()


def _items(users):
    """The items of the reports a department has to answer."""
    from ..approval.dept_part import waiting_on
    tasks = {}
    for user in users:
        if not can(user, "dept_items.edit"):
            continue
        for row in waiting_on(user):
            if row.get("can_write") or row.get("can_answer"):
                key = (row["kind"], row["a"].pk)
                tasks.setdefault(key, Task("items", row["late"])).people.add(user.pk)
    return tasks.values()


def open_tasks(users, now):
    """Every open piece of work with the people of `users` who have to do it."""
    users = [u for u in users if role_of(u) not in (None, "admin")]
    return [*_reports(now), *_claims(users), *_items(users)]
