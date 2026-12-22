"""Whether the cause type list is in use for a report, and the department an item goes to because of its cause."""
from ..models import CauseType, Department


def active_types():
    """The cause types the branch manager can pick, in order."""
    return list(CauseType.objects.filter(active=True).select_related("department"))


def types_on(pol):
    """The cause type is asked for in this report: switched on in its settings and the list isn't empty."""
    return bool(pol.cause_types) and CauseType.objects.filter(active=True).exists()


def choice_departments(pol):
    """The departments the branch may say a problem belongs to («المشكلة تبع إدارة تانية»): the ones chosen in
    «إعدادات الاعتماد», or every active one. [] when the choice is switched off."""
    if not pol.dept_choice:
        return []
    active = Department.working()
    return list(active.filter(pk__in=pol.choice_depts) if pol.choice_depts else active)


def _takes_items(dept):
    """Work can be sent to it: a department that is switched on and isn't only a line for costs."""
    return dept is not None and dept.active and not dept.cost_only


def goes_to(a, pol):
    """The department item `a` goes to: the one the branch picked, or its cause type's. None when there is none
    (routing by cause switched off, no cause type, the type has no department, or the department is switched off)."""
    if a.mode == "dept":
        return a.picked_dept if _takes_items(a.picked_dept) else None
    if not (pol.dept_routing and pol.cause_types and a.cause_type_id):
        return None
    dept = a.cause_type.department
    return dept if _takes_items(dept) else None


def dept_people(dept, branch):
    """The active people in the jobs of `dept` itself who see `branch`. A department under another one that has no jobs
    yet: the people of the bigger one (they answer for it, see inbox_page.answers_for)."""
    from ..alerts import job_people
    from ..permissions import own_jobs
    jobs = own_jobs(dept.pk) or own_jobs(dept.parent_id or dept.pk)
    return job_people([f"role:{code}" for code in jobs], branch)
