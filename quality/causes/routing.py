"""Sending corrective-action items to the department responsible for their cause, the department's answer, and the
alert when it's late.

When the branch manager sends the corrective action, each item whose cause type has a department (e.g. «صيانة» →
the maintenance department) is sent to it: its people are told, and they answer and close it from «بنود الإدارات».
The item keeps going through the approval cycle as usual; the department's answer is shown next to it.
If its cause type changes later (after a rejection), it goes to the new department, or stops being sent.

An item the branch answered with «المشكلة تبع إدارة تانية» is sent the same way, but after the review accepted it
(`route_accepted`, when the visit closes), unless «البند يوصل للإدارة بعد قبول المراجعة» is switched off."""
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from .. import workflow
from .common import goes_to
from .reach import dept_people


def _item_name(a):
    return a.line.item_name[:60]


def _clear(a):
    a.dept, a.dept_at, a.dept_reply, a.dept_done_at, a.dept_by, a.dept_late_sent = None, None, "", None, None, False


def route_items(e, pol=None):
    """Sends the items of visit `e` to the department of their cause type (only those not already there), and
    takes back the items whose cause type no longer goes to a department and which nobody answered yet."""
    pol = pol or workflow.policy(e.kind)
    for a in e.actions.select_related("line", "cause_type__department", "picked_dept").filter(
            superseded="", unanswered=False).exclude(dispute="open"):
        waits = a.mode == "dept" and pol.dept_after_review
        dept = None if waits else goes_to(a, pol)
        if dept is None:
            if a.dept_id and not a.dept_done_at:
                _clear(a)
                a.save()
            continue
        if a.dept_id == dept.pk:
            continue
        _send(a, dept, e, pol)


def route_accepted(e, pol=None):
    """Visit `e` just closed: the items the branch put on another department go to it, now that they were accepted
    (or that there is no review). Not when the visit closed because nobody answered."""
    pol = pol or workflow.policy(e.kind)
    if e.capa_missed or not e.capa_submitted_at:
        return
    for a in e.actions.select_related("line", "picked_dept").filter(answer="dept", superseded="", unanswered=False):
        dept = goes_to(a, pol)
        if dept is not None and a.dept_id != dept.pk and (a.review == "accepted" or not pol.capa_review):
            _send(a, dept, e, pol)


def _send(a, dept, e, pol):
    """Item `a` of visit `e` now waits on `dept`, and its people are told."""
    if a.dept_done_at:   # another department answered it before: its answer stays in the report's history
        workflow._log(e, a.dept_by, "dept_answer_moved", f"{_item_name(a)}: {a.dept.name}: {a.dept_reply}")
    _clear(a)
    a.dept, a.dept_at = dept, timezone.now()
    a.save()
    why = a.dept_reason[:120] if a.mode == "dept" else a.cause_type.name
    text = workflow.alert("dept_asked", الإدارة=dept.name, الساعات=pol.dept_hours, البند=_item_name(a),
                          الزيارة=workflow.name(e), النوع=why)
    workflow.notify(dept_people(dept, e.branch), text, reverse("dept_items"))


def answer(a, user, reply):
    """The department closes item `a` with its answer; the branch manager and the approver are told. False when
    someone else answered it first."""
    e = a.evaluation
    a.dept_reply, a.dept_done_at, a.dept_by = reply, timezone.now(), user
    if not type(a).objects.filter(pk=a.pk, dept_id=a.dept_id, dept_done_at__isnull=True).update(
            dept_reply=reply, dept_done_at=a.dept_done_at, dept_by=user):
        return False
    pol = workflow.policy(e.kind)
    text = workflow.alert("dept_done", الإدارة=a.dept.name, البند=_item_name(a), الزيارة=workflow.name(e),
                          الرد=reply[:120])
    people = [*workflow.branch_managers(e.branch, pol), *workflow.approvers(e.branch, pol, e)]
    workflow.notify(people, text, workflow.url(e), skip=user)
    return True


def deadline(a, pol):
    """When the department had to answer item `a`."""
    return workflow.add_hours(a.dept_at, pol.dept_hours, pol)


def open_items():
    """Items sent to a department and not answered yet (in reports that still exist)."""
    from ..models import CorrectiveAction
    return (CorrectiveAction.objects.filter(dept__isnull=False, dept_done_at__isnull=True,
                                            evaluation__deleted_at__isnull=True)
            .filter(Q(superseded="") | Q(superseded="recurring")))


def sweep_departments(now=None):
    """Once per item, when its department's time ran out: its people and the copies of «الإدارة اتأخرت» are told.
    Returns how many items it told about."""
    now = now or timezone.now()
    told = 0
    for a in open_items().filter(dept_late_sent=False).select_related("dept", "line", "evaluation__branch"):
        e = a.evaluation
        pol = workflow.policy(e.kind)
        if deadline(a, pol) > now:
            continue
        a.dept_late_sent = True
        a.save(update_fields=["dept_late_sent"])
        text = workflow.alert("dept_late", الإدارة=a.dept.name, البند=_item_name(a), الساعات=pol.dept_hours,
                              الزيارة=workflow.name(e))
        workflow.tell(e, "dept_late", text, reverse("dept_items"), pol, also=dept_people(a.dept, e.branch))
        told += 1
    return told
