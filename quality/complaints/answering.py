"""Who answers for a department when the call centre puts a complaint's responsibility on it: the jobs chosen for the
department in «إعدادات الشكاوى › المسؤولين والإدارات» (the same ones that hear of its complaints).

Someone who follows sales branches answers for those branches only (a delivery supervisor). Someone who follows none
(الإنتاج، المخازن، المشتريات) answers for the complaints of every branch, and may open them for that."""
from ..models import ComplaintDeptAction, Department
from ..permissions import allowed_branches, expand_jobs, role_of
from .telling import BRANCH, OPS, _people


def _sales_branches(user):
    return allowed_branches(user).filter(type="sales")


def _covers(user, branch):
    """Does this person answer about `branch`? (See the top of the file.)"""
    mine = _sales_branches(user)
    return not mine.exists() or mine.filter(pk=branch.pk).exists()


def answerers(dept, branch):
    """The people who hear that `dept` was asked about a complaint on `branch`, and may write its action."""
    from django.contrib.auth import get_user_model
    codes = dept.complaint_roles or []
    # «مدير الفرع صاحب الشكوى» and «مديرين التشغيل» depend on the branch: found as for any other complaint alert
    out = {u.pk: u for u in _people([c for c in codes if c in (OPS, BRANCH)], branch, "complaint.view")}
    jobs = [c for c in expand_jobs(codes) if c not in (OPS, BRANCH)]
    for u in get_user_model().objects.filter(is_active=True, profile__role__in=jobs).select_related("profile"):
        if u.pk not in out and _covers(u, branch):
            out[u.pk] = u
    return list(out.values())


def answers_for(user, dept, branch):
    """May this person write for `dept` on a complaint of `branch`? (The system admin may for any.)"""
    return role_of(user) == "admin" or any(u.pk == user.pk for u in answerers(dept, branch))


def may_answer(user, action):
    """May this person write the corrective action of `action`'s department?"""
    return answers_for(user, action.department, action.complaint.branch)


def asked_of(user):
    """The complaints put on a department that this person's job answers for: their complaints open for them even without
    «شكاوى العملاء: يشوف» (common.scoped)."""
    role = role_of(user)
    depts = [d.pk for d in Department.objects.all() if role and role in expand_jobs(d.complaint_roles)]
    if not depts:
        return ComplaintDeptAction.objects.none()
    asked = ComplaintDeptAction.objects.filter(department__in=depts)
    mine = _sales_branches(user)
    return asked.filter(complaint__branch__in=mine) if mine.exists() else asked
