"""Who is told at each step (author, approvers, branch managers, operations, sector) and sending the notifications;
the report's name, link and summary used in them."""
from django.urls import reverse

from ..permissions import (
    DEPT_PREFIX,
    UNAPPROVED,
    branch_allowed,
    department_choices,
    department_jobs,
    role_of,
    sees_unapproved,
)
from .deadlines import policy
from .people import (
    _active,
    _substitutes,
    approvers,
    branch_managers,
    followers,
    sees,
    user_label,
)

# ---------- who is told ----------

# who can be told: a fixed part of the cycle, anyone in a job of the organisation chart («role:<code>») or in a whole
# department («dept:<id>»)
AUDIENCES = [
    ("author", "المشرف اللي سجّل الزيارة"),
    ("approvers", "مدير الجودة (المعتمد)"),
    ("branch_managers", "مدير الفرع"),
    ("ops", "مدير التشغيل"),
    ("sector", "مدير القطاع"),
]


AUDIENCE_LABELS = dict(AUDIENCES)


def route(pol, code):
    """Who gets a copy of alert `code` for a report with settings `pol`: its own choice when it has one
    (report_copies.py), else the one for all the reports in the alert's settings («الإعدادات › التنبيهات»)."""
    own = (pol.routes or {}).get(code)
    if own is not None:
        return own
    from .. import alerts
    return alerts.setting(f"workflow.{code}")["to"] or []


def audience_label(code):
    if code.startswith("role:"):
        from ..permissions import role_name
        return role_name(code[5:])
    if code.startswith(DEPT_PREFIX):
        return dict(department_choices()).get(code, code)
    return AUDIENCE_LABELS.get(code, code)


def resolve(e, codes, pol=None):
    """The users behind audience codes for visit `e`."""
    pol = pol or policy(e.kind)
    out = []
    ops = sector = None
    for code in codes or ():
        if code == "author":
            out.append(e.created_by)
        elif code == "approvers":
            out += approvers(e.branch, pol, e)
        elif code == "branch_managers":
            out += branch_managers(e.branch, pol)
        elif code in ("ops", "sector"):
            if ops is None:
                ops, sector = followers(e.branch, pol)
            out += ops if code == "ops" else sector
        elif code.startswith(("role:", DEPT_PREFIX)):
            jobs = [code[5:]] if code.startswith("role:") else department_jobs(code)
            out += [u for u in _active() if role_of(u) in jobs and branch_allowed(u, e.branch) and sees(u, e)]
    # a report seen by person (a branch visit) is told only to whoever may open it
    return [u for u in out if u and (u == e.created_by or sees(u, e))]


def tell(e, code, text, link, pol=None, skip=None, also=()):
    """Notify whoever has to act (`also`) plus whoever gets a copy of alert `code`."""
    pol = pol or policy(e.kind)
    users = [*also, *resolve(e, route(pol, code), pol)]
    if e.status in UNAPPROVED and not e.rtype.by_chain:
        # not approved yet: the operations side hears nothing until it is, whatever the settings say
        users = [u for u in users if u and sees_unapproved(u, e.kind)]
    notify(users, text, link, skip=skip)


# ---------- helpers ----------

def alert(code, **values):
    """The text of the approval alert `code` (workflow/alert_list.py) with its fields filled in, or "" when it's
    switched off in its settings (then nobody is told)."""
    from .. import alerts
    return alerts.text(f"workflow.{code}", **values)


def notify(users, text, url="", skip=None):
    from ..models import Notification
    if not text:   # the alert is switched off
        return
    seen = {}
    for u in users:
        if u and u.pk not in seen and (skip is None or u.pk != skip.pk):
            seen[u.pk] = (u, text)
    # whoever stands in for an absent person today gets their notifications too
    for absent_id, subs in _substitutes([u for u, _ in seen.values()]).items():
        for s in subs:
            if s.pk not in seen and (skip is None or s.pk != skip.pk):
                seen[s.pk] = (s, f"(نيابة عن {user_label(seen[absent_id][0])}) {text}")
    Notification.objects.bulk_create([Notification(user=u, text=t[:300], url=url) for u, t in seen.values()])


def _log(evaluation, user, new, note=None, extra=(), old_percent=None):
    from ..models import EvaluationChange
    pct = evaluation.totals()[2]
    EvaluationChange.objects.create(
        evaluation=evaluation, user=user, user_label=user_label(user) if user else "النظام",
        created=False, old_percent=pct if old_percent is None else old_percent, new_percent=pct,
        details=[{"kind": "status", "section": "", "item": "", "old": note, "new": new}, *extra])


def name(e):
    # the date is wrapped in a left-to-right isolate so it isn't reversed inside Arabic text
    what = "" if e.kind == "quality" else f"{e.kind_label} "
    return f"{what}{e.branch.name} — ⁦{e.date:%Y‑%m‑%d}⁩"


def what(e):
    return "زيارة جودة" if e.kind == "quality" else e.kind_label


def url(e):
    return reverse("detail", args=[e.pk])


def capa_url(e):
    return reverse("capa", args=[e.pk])
