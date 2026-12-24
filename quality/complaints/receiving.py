"""The departments that customer complaints go to («إعدادات الشكاوى › المسؤولين والإدارات»). They are the company's own
departments (models/departments.py), not a second list: here one of them is only switched on for complaints, and the
jobs that hear of its complaints are chosen. Adding, renaming or deleting a department is done from «الهيكل التنظيمي»."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from ..models import Branch, Complaint, Department
from ..permissions import DEPT_PREFIX, can, department_choices, expand_jobs, role_of, roles
from .telling import BRANCH, OPS, _ops_people, branch_people, job_choices


def receiving():
    """The departments complaints may go to."""
    return Department.objects.filter(takes_complaints=True)


def start(dept):
    """Switch `dept` on for complaints; everyone in it hears of them until other jobs are chosen. Doesn't save."""
    dept.takes_complaints = True
    dept.complaint_roles = dept.complaint_roles or [f"{DEPT_PREFIX}{dept.pk}"]


def why_not_stop(dept):
    """Why `dept` can't be switched off for complaints: some responsibles still belong to it ("" when it can)."""
    names = "، ".join(dept.responsibles.values_list("name", flat=True)) if dept.pk else ""
    return f"فيه مسؤولين تبع «{dept.name}» ({names}): انقلهم لإدارة تانية الأول." if names else ""


def used_in(dept):
    """How many complaints went to `dept`."""
    return Complaint.objects.filter(department_ref=dept).count()


def _reach_count(codes):
    """How many people the chosen jobs reach, over all the branches."""
    from django.contrib.auth import get_user_model
    if not codes:
        return 0
    jobs = [c for c in expand_jobs(codes) if c not in (OPS, BRANCH)]
    people = set(get_user_model().objects.filter(is_active=True, profile__role__in=jobs)
                 .values_list("pk", flat=True))
    for b in Branch.objects.filter(active=True) if OPS in codes or BRANCH in codes else []:
        if OPS in codes:
            people |= {u.pk for u in _ops_people(b)}
        if BRANCH in codes:
            people |= {u.pk for u in branch_people(b)}
    return len(people)


def context():
    """What the settings page shows: the departments switched on, the ones that can be, and the jobs to choose."""
    choices = job_choices()
    names = dict(choices)
    depts = list(receiving())
    for d in depts:
        d.role_names = [names[code] for code in d.complaint_roles or [] if code in names]
        d.reaches = _reach_count(d.complaint_roles)
    return {"depts": depts, "jobs": choices,
            "other_depts": Department.objects.filter(takes_complaints=False, active=True)}


def save(request, action):
    """The page's buttons: «add» switches a department on, «save» keeps who hears of its complaints and
    whether it replies to them, «stop» switches it
    off. Returns the place on the page to go back to."""
    dept = get_object_or_404(Department, pk=request.POST.get("pk") or 0)
    if action == "stop":
        problem = why_not_stop(dept)
        if problem:
            raise ValueError(problem)
        dept.takes_complaints = False
        dept.save()
        messages.success(request, f"«{dept.name}» مابقتش تستقبل شكاوى. الشكاوى القديمة بتاعتها زي ما هي.")
        return ""
    if action not in ("add", "save"):
        raise PermissionDenied
    if action == "add":
        start(dept)
        messages.success(request, f"«{dept.name}» بقت تستقبل شكاوى.")
    else:
        valid = {*roles(), OPS, BRANCH, *(code for code, _ in department_choices())}
        dept.replies_complaints = bool(request.POST.get("replies"))
        old = expand_jobs(dept.complaint_roles)
        dept.complaint_roles = [c for c in request.POST.getlist("roles") if c in valid]
        # these jobs open the department's complaints: nobody gives that to their own job
        mine = role_of(request.user)
        if mine in expand_jobs(dept.complaint_roles) and mine not in old and not can(request.user, "complaint.view"):
            raise ValueError("ماينفعش تضيف وظيفتك انت: اللي يختارها لازم يكون بيشوف الشكاوى.")
        messages.success(request, f"اتحفظ مين يوصله شكاوى «{dept.name}».")
    dept.save()
    return f"#d{dept.pk}"
