"""Who is told about a complaint. A new one goes to the department of whoever is responsible for it
(and, when more than one responsible was chosen, to each of their departments):

- on the branch (تجهيز، تعبئة، موظف فرع) → «التشغيل»: the branch's own manager («@branch») and its operations
  managers («@ops», from the organisation chart);
- on the driver or the delivery supervisor → «الدليفري»; on the call centre → «الكول سنتر»;
- a whole department of the organisation chart («dept:<id>», كل إدارة الدليفري): every job in it, as it is now;
- سلامة الغذاء (a type with «يروح لمشرفين الجودة»), whoever is responsible → the branch, and every quality supervisor
  («complaint_safety.edit») in one pool: the first who takes it follows it up.

Who gets each alert, and its text, is set in «التنبيهات» (alerts.py), and the people of each department in «المسؤولين والإدارات»
(receiving.py); this file finds the people."""
from django.urls import reverse

from ..models import Notification
from ..permissions import allowed_branches, can, department_choices, expand_jobs, role_choices

# ── notifications ──────────────────────────────────────────────────────────────────────────────────────────────

OPS = "@ops"   # a department job meaning «the branch's operations managers» in the organisation chart


OPS_LABEL = "مديرين التشغيل (حسب الهيكل)"


BRANCH = "@branch"   # a department job meaning «the complaint's branch: its manager»


BRANCH_LABEL = "مدير الفرع صاحب الشكوى"


def _staff():
    """Active people, without the system admins (they have every permission but aren't part of a branch or a pool)."""
    from django.contrib.auth import get_user_model
    return get_user_model().objects.filter(is_active=True).exclude(profile__role="admin").select_related("profile")


def branch_people(branch):
    """The branch's own people: whoever writes its corrective action («complaint.capa») and sees it."""
    return [u for u in _staff()
            if can(u, "complaint.capa") and allowed_branches(u).filter(pk=branch.pk).exists()]


def safety_pool():
    """Every quality supervisor of the food-safety pool (whatever their branches)."""
    return [u for u in _staff()
            if can(u, "complaint_safety.edit")]


def _ops_people(branch):
    """The operations managers who follow `branch`: the jobs above its branch managers in the chart."""
    from ..workflow import followers
    return followers(branch)[0]


def _people(role_codes, branch, cap):
    """Active people in these jobs who have `cap` and see `branch` («ops» = the branch's operations managers)."""
    from django.contrib.auth import get_user_model
    if not role_codes:
        return []
    out = {}
    jobs = [c for c in expand_jobs(role_codes) if c not in (OPS, BRANCH)]   # «dept:<id>» = the jobs in it
    if jobs:
        for u in get_user_model().objects.filter(is_active=True, profile__role__in=jobs).select_related("profile"):
            if can(u, cap) and allowed_branches(u).filter(pk=branch.pk).exists():
                out[u.pk] = u
    if OPS in role_codes:
        for u in _ops_people(branch):
            if can(u, cap):
                out.setdefault(u.pk, u)
    if BRANCH in role_codes:
        for u in branch_people(branch):
            out.setdefault(u.pk, u)
    return list(out.values())


def departments(c):
    """The departments told about complaint `c`: its own (the main responsible's), then those of its other
    responsibles (each once)."""
    from ..models import ComplaintResponsible
    out = [c.department_ref] if c.department_ref else []
    names = c.extra_responsibles or []
    for r in ComplaintResponsible.objects.filter(name__in=names).select_related("department"):
        if r.department and r.department not in out:
            out.append(r.department)
    return out


def full_name(user):
    return user.get_full_name() or user.username


def charge_askers(branch):
    """Who may be named as the one who asked for a charge: the real people who manage `branch` — its own managers,
    then the operations managers and the sector managers above them in the organisation chart.
    Returns [(group title, [names])], leaving out an empty group."""
    from ..workflow import followers
    ops, sector = followers(branch)
    groups = [("مديرين الفرع", branch_people(branch)), ("مديرين التشغيل", ops), ("مديرين القطاع", sector)]
    seen, out = set(), []
    for title, people in groups:
        names = sorted({full_name(u) for u in people if not u.is_superuser} - seen)   # real managers, not the admin
        seen.update(names)
        if names:
            out.append((title, names))
    return out


def job_choices():
    return [(BRANCH, BRANCH_LABEL), (OPS, OPS_LABEL), *department_choices(), *role_choices()]


def tell(users, c, text, by=None):
    """Tell these people (each once, not `by`) about a change on complaint `c`."""
    seen = {getattr(by, "pk", None)}
    _notify_one([u for u in users if u is not None and not (u.pk in seen or seen.add(u.pk))], c, text)


def _notify_one(users, c, text):
    url = reverse("complaint_detail", args=[c.pk])
    users = [u for u in users if u is not None]
    if users:
        Notification.objects.bulk_create(Notification(user=u, url=url, text=text[:300]) for u in users)
