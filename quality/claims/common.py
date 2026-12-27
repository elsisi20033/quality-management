"""Whether the claims are ready to use, which claims a person sees, and what they may do with one."""
from django.db.models import Q

from ..causes.inbox_page import answers_for, own_department, seen_departments
from ..models import Claim, ClaimSettings, Department
from ..page_memo import once
from ..permissions import allowed_branches, branch_allowed, can, role_of

MOST_TEXT = 4000   # letters in a claim's problem; only against someone filling the database


def _maintenance_ready(s):
    """The maintenance department is chosen (without it a claim has nobody to count on)."""
    return bool(s.department and s.department.active)


def route_departments(s=None):
    """The departments an operations claim may be sent to: the ones chosen in the settings, or every working one but
    maintenance and human resources."""
    s = s or ClaimSettings.get()
    return once("claim departments", lambda: _route_departments(s))


def _route_departments(s):
    working = Department.working()
    chosen = working.filter(pk__in=s.ops_departments.values("pk"))
    return list(chosen or working.exclude(pk__in=[pk for pk in (s.department_id, s.hr_department_id) if pk]))


def departments_for(claim, s=None):
    """The departments whoever approves `claim` may send it to. A staff claim goes to human resources; only when they
    gave it back may it go to another department."""
    s = s or ClaimSettings.get()
    if claim.is_ops:
        return route_departments(s)
    fixed = s.hr_department if claim.is_staff else s.department
    found = [fixed] if fixed and fixed.active else []
    return found + (route_departments(s) if claim.is_staff and claim.routed_at else [])


def ready_kinds(s=None):
    """The kinds of claim that can be opened now («maintenance», «operations», «staff»)."""
    s = s or ClaimSettings.get()
    if not s.enabled:
        return []
    ready = {"maintenance": _maintenance_ready(s), "operations": s.ops_on and bool(route_departments(s)),
             "staff": s.staff_on and bool(s.hr_department and s.hr_department.active)}
    return [kind for kind, ok in ready.items() if ok]


def is_missing_department():
    """Switched on, but maintenance claims can't work yet because their department isn't chosen."""
    s = ClaimSettings.get()
    return s.enabled and not _maintenance_ready(s)


def handler_id(claim, s=None):
    """The id of the department that answers `claim` (None: not sent to one yet). A maintenance claim has a `dept` only
    when it was handed to another department (charge.hand_over)."""
    if claim.is_maintenance and not claim.dept_id:
        return (s or ClaimSettings.get()).department_id
    return claim.dept_id


def charge_id(claim):
    """The id of the department the claim's score counts on, or None for the branch: what the quality team decided,
    or the department that answers it as long as they haven't."""
    if claim.charge == "branch":
        return None
    return claim.charge_dept_id or handler_id(claim)


def workable(user):
    """The claims `user` may answer: those of their own department. Someone whose job is in no department (above
    them all) answers any. A maintenance claim also needs its branch to be one of theirs; the others don't,
    because the warehouse or human resources work for every branch without having them. A staff claim is only for its
    own department (and the system admin)."""
    if not can(user, "claim_work.edit"):
        return Claim.objects.none()
    mine = Q(kind="maintenance", dept__isnull=True, branch__in=allowed_branches(user)) | Q(dept__isnull=False)
    if own_department(user):
        depts = answers_for(user)
        ours = Q(dept__in=depts)
        if ClaimSettings.get().department_id in depts:
            ours |= Q(kind="maintenance", dept__isnull=True)
        mine &= ours
    elif role_of(user) != "admin":
        mine &= ~Q(kind="staff")
    return Claim.objects.filter(mine)


def visible(user):
    """The claims `user` may see: those of their branches, the ones they opened, and the ones sent to their
    department or counting on it. A staff claim is seen by fewer people (staff.py)."""
    if not can(user, "claim.view"):
        return Claim.objects.none()
    theirs = Q(opened_by=user) | Q(dept__in=seen_departments(user))
    others = Q(branch__in=allowed_branches(user)) | Q(charge="dept", charge_dept__in=seen_departments(user))
    return (Claim.objects.filter(theirs | (~Q(kind="staff") & others) | (Q(kind="staff") & may_see_staff(user)))
            .select_related("branch", "urgency", "opened_by", "item", "dept", "suggested", "charge_dept", "maint_type"))


def may_open(user, branch):
    """May open a claim for `branch`."""
    return can(user, "claim.edit") and branch_allowed(user, branch)


def may_work(user, claim):
    """May answer the claim for its department (its date and state)."""
    return workable(user).filter(pk=claim.pk).exists()


def may_confirm(user, claim):
    """May say it is really solved or not: whoever opened it, or may open one for the branch; never the people who
    answer it (they would confirm their own work, also when they opened it), except the system admin."""
    asks = can(user, "claim.edit") if user.pk == claim.opened_by_id else may_open(user, claim.branch)
    return asks and (role_of(user) == "admin" or not may_work(user, claim))


# imported last: staff.py is about the claims of this file
from .staff import may_see_staff  # noqa: E402
