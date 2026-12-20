"""Who is told of each event (author, approvers, branch managers, operations, sector) and sending the notifications;
the report's name, link and summary used in them."""
from django.urls import reverse

from ..permissions import UNAPPROVED, branch_allowed, role_of, sees_unapproved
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

# who can be told: a fixed part of the cycle, or anyone in a job of the organisation chart («role:<code>»)
AUDIENCES = [
    ("author", "المشرف اللي سجّل الزيارة"),
    ("approvers", "مدير الجودة (المعتمد)"),
    ("branch_managers", "مدير الفرع"),
    ("ops", "مدير التشغيل"),
    ("sector", "مدير القطاع"),
]


AUDIENCE_LABELS = dict(AUDIENCES)


# the steps that send notifications, and who gets a copy by default. Whoever has to act next is always told
# (the quality manager for a new visit, the supervisor for a rejection, the branch manager for the corrective
# action); these are the people told besides them.
EVENTS = [
    ("submitted", "زيارة جديدة أو اتعدّلت بعد الرفض", "مدير الجودة بيوصله دايماً", []),
    ("returned", "رفض الزيارة ورجوعها للمشرف", "المشرف بيوصله دايماً", []),
    ("approved", "اعتماد الزيارة", "مدير الفرع بيوصله دايماً لو فيه إجراء تصحيحي",
     ["branch_managers", "ops", "sector"]),
    ("auto_approved", "اعتماد تلقائي (المدة خلصت)", "زيادة على اللي بيوصلهم الاعتماد", ["approvers"]),
    ("recurring", "مشكلة متكررة من الزيارة اللي فاتت", "", ["ops"]),
    ("capa_submitted", "إرسال الإجراء التصحيحي", "مدير الجودة بيوصله دايماً للمراجعة", ["ops", "sector"]),
    ("capa_rejected", "رفض الإجراء التصحيحي", "مدير الفرع بيوصله دايماً", ["ops", "sector"]),
    ("capa_auto", "قبول تلقائي للإجراء (المدة خلصت)", "", ["approvers"]),
    ("critical", "بند حرج اتقيّم 0 (تنبيه فوري، حتى قبل الاعتماد)", "مدير التشغيل بيوصله دايماً", []),
    ("closed", "قفل الزيارة", "", ["branch_managers", "ops", "sector"]),
    ("capa_missed", "قفل الزيارة من غير إجراء تصحيحي (المدة النهائية خلصت)", "مدير الفرع بيوصله دايماً",
     ["ops", "sector"]),
    ("overdue", "مدة خطوة خلصت من غير اعتماد تلقائي", "", ["approvers"]),
    ("dept_late", "الإدارة اتأخرت في الرد على بند اتبعتلها", "ناس الإدارة بيوصلهم دايماً", ["ops"]),
    ("verify_failed", "إجراء متنفذش (اتأكد في الزيارة اللي بعدها)", "مدير الفرع بيوصله دايماً", ["ops"]),
    ("capa_habit", "فرع قفل كذا زيارة من غير إجراء تصحيحي", "", ["ops", "sector"]),
]


EVENT_DEFAULTS = {code: default for code, _, _, default in EVENTS}


def route(pol, event):
    """Who gets a copy at `event` (audience codes), as set in «إعدادات الاعتماد»."""
    routes = pol.routes or {}
    return routes[event] if event in routes else EVENT_DEFAULTS.get(event, [])


def audience_label(code):
    if code.startswith("role:"):
        from ..permissions import role_name
        return role_name(code[5:])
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
        elif code.startswith("role:"):
            out += [u for u in _active() if role_of(u) == code[5:] and branch_allowed(u, e.branch) and sees(u, e)]
    return [u for u in out if u]


def tell(e, event, text, link, pol=None, skip=None, also=()):
    """Notify whoever has to act (`also`) plus the copies set for `event`."""
    pol = pol or policy(e.kind)
    users = [*also, *resolve(e, route(pol, event), pol)]
    if e.status in UNAPPROVED and not e.rtype.by_chain:
        # not approved yet: the operations side hears nothing until it is, whatever the settings say
        users = [u for u in users if u and sees_unapproved(u)]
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
