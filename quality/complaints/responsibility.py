"""«المسؤولية والسبب الجذري»: after looking into a complaint, the call-centre manager or a supervisor
(«complaint_cause.edit») says which departments the problem is on (الإنتاج، المخازن، المشتريات...) and its root cause.

Each department chosen is told at once (ComplaintDeptAction). It owes a corrective action only when the problem's type
asks for one («يطلب إجراء تصحيحي من الإدارة المسؤولة» in «إعدادات الشكاوى», e.g. سلامة الغذاء); once it writes it,
whoever sets the responsibility is told. The departments offered are the ones that receive complaints, and the root causes a
list, both kept in «إعدادات الشكاوى». This changes neither who pays the compensation nor the «المسؤول» chosen when the
complaint was recorded, and the customer's feedback call doesn't wait for it."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .. import deleted
from ..models import ComplaintDeptAction, Department
from ..permissions import can
from . import alerts
from .answering import answerers, may_answer
from .common import options
from .followup import _name, log

CAP = "complaint_cause.edit"


def _choices(c=None):
    """The departments that may be chosen: the working ones that receive complaints, plus the ones already asked."""
    asked = {a.department_id for a in c.dept_actions.all()} if c else set()
    return [d for d in Department.in_order()
            if (d.takes_complaints and d.active and not d.cost_only) or d.pk in asked]


def _keeps(c, action):
    """A department that wrote the action the complaint asks for can't be unticked."""
    return bool(c.dept_action_required and action.action)


def form_context(user, c=None):
    """What the form needs (_responsibility_fields.html); {} for whoever can't set it."""
    if not can(user, CAP):
        return {}
    asked = {a.department_id: a for a in c.dept_actions.all()} if c else {}
    depts = [{"dept": d, "asked": d.pk in asked, "answered": bool(d.pk in asked and _keeps(c, asked[d.pk]))}
             for d in _choices(c)]
    return {"root_form": {"depts": depts, "roots": options("root", c.root_cause if c else "")}}


def actions_for(user, c):
    """The departments that owe `c` a corrective action, each with whether this person may write it."""
    if not c.dept_action_required:
        return []
    return [{"a": a, "may_write": may_answer(user, a)}
            for a in c.dept_actions.select_related("department", "written_by", "complaint__branch")]


def _save_root(post, c, user):
    """Keeps the root cause and its explanation. Returns whether anything changed."""
    root = post.get("root_cause", "").strip()
    if root not in options("root", c.root_cause):
        root = ""
    note = post.get("root_note", "").strip()
    if (root, note) == (c.root_cause, c.root_note):
        return False
    c.root_cause, c.root_note, c.root_by, c.root_at = root, note, user, timezone.now()
    c.save(update_fields=["root_cause", "root_note", "root_by", "root_at", "updated_at"])
    log(c, user, f"السبب الجذري: {root or note or 'اتشال'}")
    return True


def _save_departments(post, c, user):
    """Asks the departments newly ticked, and drops the unticked ones (not one that wrote its action).
    Returns (the new actions, whether one was dropped)."""
    ticked = set(post.getlist("ask_dept"))
    asked = {a.department_id: a for a in c.dept_actions.select_related("department")}
    new, dropped = [], False
    for dept in _choices(c):
        action, wanted = asked.get(dept.pk), str(dept.pk) in ticked
        if wanted and not action:
            new.append(ComplaintDeptAction.objects.create(complaint=c, department=dept, asked_by=user,
                                                          note=post.get("ask_note", "").strip()))
            log(c, user, f"المسؤولية على «{dept.name}»" + (": مطلوب إجراء تصحيحي" if c.dept_action_required else ""))
        elif action and not wanted and not _keeps(c, action):
            if action.action:   # written when actions were still asked for: a copy goes to «المحذوفات»
                action.delete()
            else:
                with deleted.for_good():   # nobody wrote anything in it: nothing to keep
                    action.delete()
            log(c, user, f"المسؤولية اتشالت من على «{dept.name}»")
            dropped = True
    return new, dropped


def save(request, c):
    """Keeps the form, tells the departments newly asked, and warns when one of them has nobody to tell.
    Returns whether anything changed."""
    user = request.user
    with transaction.atomic():
        root_changed = _save_root(request.POST, c, user)
        new, dropped = _save_departments(request.POST, c, user)
    for action in new:
        dept = action.department
        alerts.send("dept_asked" if c.dept_action_required else "dept_told", c, by=user, dept=dept,
                    الاسم=_name(user), الإدارة=dept.name, الملاحظة=action.note)
        if not answerers(dept, c.branch):
            messages.warning(request, f"المسؤولية اتسجلت على «{dept.name}»، بس مفيش حد شغال في وظايفها علشان "
                                      + ("يوصله التنبيه ويكتب الإجراء." if c.dept_action_required
                                         else "يوصله التنبيه."))
    return root_changed or bool(new) or dropped


def write_action(request, c):
    """The department writes the cause and its corrective action (or changes them)."""
    P, user = request.POST, request.user
    pk = P.get("dept_action", "")
    action = c.dept_actions.select_related("department").filter(pk=pk).first() if pk.isdigit() else None
    if action is None or not c.dept_action_required or not may_answer(user, action):
        raise PermissionDenied
    cause, text = P.get("dept_cause", "").strip(), P.get("dept_text", "").strip()
    if not cause or not text:
        messages.error(request, "اكتب سبب المشكلة والإجراء التصحيحي.")
        return
    first = not action.action
    action.cause, action.action, action.written_by, action.written_at = cause, text, user, timezone.now()
    action.save()
    log(c, user, f"«{action.department.name}» {'كتبت' if first else 'عدّلت'} الإجراء التصحيحي")
    if first:
        alerts.send("dept_written", c, by=user, الاسم=_name(user), الإدارة=action.department.name)
    messages.success(request, "اتحفظ الإجراء التصحيحي.")
