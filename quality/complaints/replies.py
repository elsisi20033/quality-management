"""«المتابعات»: the conversation on a complaint. A department it went to (e.g. الدليفري) writes what happened on its side,
the call centre answers it, the department writes again, and so on: nothing closes it, not even a finished complaint.

Who writes, each under its own name:
- a department: the ones with «بترد على الشكوى» in «إعدادات الشكاوى › المسؤولين والإدارات», and any the
  responsibility was put on (responsibility.py). Only the jobs chosen there for the department (answering.py);
- the call centre: «complaint_talk.edit»;
- the branch: only when a corrective action is asked of it.

What a department or the branch writes is told to the call centre, and what the call centre writes is told to them.
Nothing waits for a reply: the complaint's stage doesn't change. Reading them all in order: updates.py."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied

from ..models import ComplaintReply
from ..permissions import allowed_branches, can
from .answering import answerers, answers_for
from .common import may_change
from .followup import _name, log
from .telling import _people, branch_people, departments
from . import alerts

CARE_CAP = "complaint_talk.edit"


def _asked(c):
    """The departments the responsibility was put on."""
    return [a.department for a in c.dept_actions.select_related("department")]


def _departments(c):
    """The departments that write on `c`: the responsible ones that reply to complaints, then the ones asked."""
    asked = _asked(c)
    return [d for d in departments(c) if d.replies_complaints and d not in asked] + asked


def waited_people(c):
    """Who hears of what the call centre wrote: the people of those departments, and the branch when it owes an
    action. Only people who can open the complaint."""
    asked, out = _asked(c), []
    for dept in _departments(c):
        out += answerers(dept, c.branch) if dept in asked else _people(dept.complaint_roles, c.branch, "complaint.view")
    return out + (branch_people(c.branch) if c.capa_required else [])


def care_writers(c):
    """The people of the call centre who wrote on `c` and still work here."""
    lines = c.dept_replies.filter(side="care", by__is_active=True).select_related("by__profile")
    return list({r.by_id: r.by for r in lines}.values())


def told_sides(c):
    """The names of whom the call centre's reply goes to, shown beside the form. None = the alert is switched off or
    goes to other people («إعدادات الشكاوى › التنبيهات»), so the page says nothing about it."""
    alert = alerts.setting("care_reply")
    if not alert["on"] or "talking" not in alert["to"]:
        return None
    return [d.name for d in _departments(c)] + (["الفرع"] if c.capa_required else [])


def writes_as(user, c):
    """The names this person may write under: [{key, name, side, dept}] (usually one, or none)."""
    out = []
    if can(user, CARE_CAP) and may_change(user, c):
        out.append({"key": "care", "name": "الكول سنتر", "side": "care", "dept": None})
    out += [{"key": str(d.pk), "name": d.name, "side": "dept", "dept": d}
            for d in _departments(c) if answers_for(user, d, c.branch)]
    if c.capa_required and can(user, "complaint.capa") and allowed_branches(user).filter(pk=c.branch_id).exists():
        out.append({"key": "branch", "name": "الفرع", "side": "branch", "dept": None})
    return out


def save(request, c):
    """Adds what was written, keeps it in the log and tells the other side."""
    P, user = request.POST, request.user
    writer = next((w for w in writes_as(user, c) if w["key"] == P.get("reply_dept")), None)
    if writer is None:
        raise PermissionDenied
    text = P.get("reply_text", "").strip()
    if not text:
        messages.error(request, "اكتب الرد الأول.")
        return
    ComplaintReply.objects.create(complaint=c, side=writer["side"], department=writer["dept"], text=text, by=user)
    if writer["side"] == "care":
        log(c, user, "الكول سنتر كتب متابعة على الشكوى")
        alerts.send("care_reply", c, by=user, الاسم=_name(user), الرد=text)
    else:
        name = f"فرع {c.branch}" if writer["side"] == "branch" else writer["name"]
        log(c, user, f"«{name}» ردت على الشكوى" if writer["dept"] else f"«{name}» رد على الشكوى")
        alerts.send("dept_reply", c, by=user, الاسم=_name(user), الإدارة=name, الرد=text)
    messages.success(request, "اتبعت الرد.")


def save_call(c, user, result, note, at):
    """Keeps a call to the customer as its own line: the calls before it stay as they were."""
    ComplaintReply.objects.create(complaint=c, side="care", call_result=result, text=note, by=user, at=at)


def keep_old_call(c):
    """A call saved before the calls had their own lines (or brought from the sheet) gets its line, so the next one
    doesn't replace it."""
    if c.feedback and not c.dept_replies.exclude(call_result="").exists():
        save_call(c, c.feedback_by, c.feedback, c.feedback_note, c.feedback_at or c.created_at)
