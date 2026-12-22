"""«رد الإدارة على الشكوى»: a department the complaint went to (the one responsible, or one it was put on) writes what
happened on its side, e.g. الدليفري. Only departments with «بترد على الشكوى» in «إعدادات الشكاوى › المسؤولين والإدارات»,
and only the jobs chosen there for the department (answering.py). It can write more than once; the call centre is told
each time. Nothing waits for a reply: it is separate from the corrective action (responsibility.py) and from the
customer's feedback call."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied

from ..models import ComplaintReply
from . import alerts
from .answering import answers_for
from .followup import _name, log
from .telling import departments


def _departments(c):
    """The departments of `c` that reply to complaints: the responsible ones, then the ones it was put on."""
    out = departments(c)
    out += [a.department for a in c.dept_actions.select_related("department") if a.department not in out]
    return [d for d in out if d.replies_complaints]


def may_reply_for(user, c):
    """The departments this person may write a reply for (usually their own, or none)."""
    return [d for d in _departments(c) if answers_for(user, d, c.branch)]


def save(request, c):
    """Adds a department's reply, keeps it in the log and tells the call centre."""
    P, user = request.POST, request.user
    dept = next((d for d in may_reply_for(user, c) if str(d.pk) == P.get("reply_dept")), None)
    if dept is None:
        raise PermissionDenied
    text = P.get("reply_text", "").strip()
    if not text:
        messages.error(request, "اكتب الرد الأول.")
        return
    ComplaintReply.objects.create(complaint=c, department=dept, text=text, by=user)
    log(c, user, f"«{dept.name}» ردت على الشكوى")
    alerts.send("dept_reply", c, by=user, الاسم=_name(user), الإدارة=dept.name, الرد=text)
    messages.success(request, "اتبعت الرد.")
