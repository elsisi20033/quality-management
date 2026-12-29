"""Sending the problems of a department's items to it once the report is approved, its corrective action, the
quality manager's review and the alert when the department is late."""
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from .. import workflow


def _item(a):
    return a.line.item_name[:60]


def _people(dept, branch):
    """The people of `dept` who hear of an item of `branch`."""
    from ..causes import dept_people
    return dept_people(dept, branch)


def _on(pol):
    return pol.enabled and pol.owned_route


def sync(e, pol=None):
    """One action per problem line of a department in approved report `e`: the missing ones are made and their
    department told; the ones whose line is no longer a problem (or no longer the department's) are dropped."""
    from ..deleted import for_good
    from ..models import DeptAction
    pol = pol or workflow.policy(e.kind)
    if not _on(pol) or not e.locked:
        return
    have = {a.line_id: a for a in e.dept_actions.all()}
    wanted = {l.pk: l for l in e.lines.select_related("department") if l.problem and l.department_id
              and l.department.active and not l.claimed_at}   # a reported fault is followed on its claim
    for line_id, a in have.items():
        if line_id in wanted and wanted[line_id].department_id == a.dept_id:
            continue
        if a.sent_at:      # the department wrote it: a copy goes to «المحذوفات»
            a.delete()
        else:              # made by the app and nobody filled it in
            with for_good():
                a.delete()
    kept = set(e.dept_actions.values_list("line_id", flat=True))
    for line_id, l in wanted.items():
        if line_id in kept:
            continue
        a = DeptAction.objects.create(evaluation=e, line=l, dept=l.department)
        text = workflow.alert("owned_asked", الإدارة=a.dept.name, الساعات=pol.dept_hours, البند=_item(a),
                              الزيارة=workflow.name(e))
        workflow.notify(_people(a.dept, e.branch), text, reverse("owned_items"))


def send(a, user, data):
    """The department sends its action (`data`: cause, immediate, preventive, owner, due). It goes to the quality
    manager's review, or is accepted straight away when the review is switched off."""
    e = a.evaluation
    pol = workflow.policy(e.kind)
    for f in ("cause", "immediate", "preventive", "owner", "due"):
        setattr(a, f, data.get(f))
    a.sent_at, a.sent_by, a.review_note = timezone.now(), user, ""
    if not pol.owned_review:
        a.state, a.reviewed_at, a.reviewed_by = "accepted", a.sent_at, None
        a.save()
        return
    a.state = "sent"
    a.save()
    text = workflow.alert("owned_sent", الإدارة=a.dept.name, البند=_item(a), الزيارة=workflow.name(e),
                          الإجراء=a.preventive[:120])
    workflow.notify(workflow.approvers(e.branch, pol, e), text, reverse("owned_items") + "?state=sent", skip=user)


def accept(a, user):
    a.state, a.reviewed_at, a.reviewed_by, a.review_note = "accepted", timezone.now(), user, ""
    a.save(update_fields=["state", "reviewed_at", "reviewed_by", "review_note"])
    text = workflow.alert("owned_accepted", الإدارة=a.dept.name, البند=_item(a), الزيارة=workflow.name(a.evaluation))
    workflow.notify(_people(a.dept, a.evaluation.branch), text, reverse("owned_items") + "?state=done", skip=user)


def reject(a, user, reason):
    """Back to the department with the reason; its time to answer starts again."""
    pol = workflow.policy(a.evaluation.kind)
    a.state, a.reviewed_at, a.reviewed_by, a.review_note = "returned", timezone.now(), user, reason
    a.asked_at, a.late_sent = timezone.now(), False
    a.save(update_fields=["state", "reviewed_at", "reviewed_by", "review_note", "asked_at", "late_sent"])
    text = workflow.alert("owned_returned", الإدارة=a.dept.name, البند=_item(a), الزيارة=workflow.name(a.evaluation),
                          السبب=reason[:200], الساعات=pol.dept_hours)
    workflow.notify(_people(a.dept, a.evaluation.branch), text, reverse("owned_items"), skip=user)


def deadline(a, pol):
    """When the department had to send its action."""
    return workflow.add_hours(a.asked_at, pol.dept_hours, pol)


def open_actions():
    """Actions the department still has to write, in reports that still exist."""
    from ..models import DeptAction
    return DeptAction.objects.filter(Q(state="open") | Q(state="returned"), evaluation__deleted_at__isnull=True)


def sweep(now=None):
    """Once per action, when its department's time ran out: its people and the copies of «الإدارة اتأخرت» are
    told. Returns how many it told about."""
    now = now or timezone.now()
    told = 0
    for a in open_actions().filter(late_sent=False).select_related("dept", "line", "evaluation__branch"):
        e = a.evaluation
        pol = workflow.policy(e.kind)
        if deadline(a, pol) > now:
            continue
        a.late_sent = True
        a.save(update_fields=["late_sent"])
        text = workflow.alert("dept_late", الإدارة=a.dept.name, البند=_item(a), الساعات=pol.dept_hours,
                              الزيارة=workflow.name(e))
        workflow.tell(e, "dept_late", text, reverse("owned_items"), pol, also=_people(a.dept, e.branch))
        told += 1
    return told
