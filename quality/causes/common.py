"""Whether the cause type list is in use for a report, and the department an item goes to because of its cause."""
from ..models import CauseType


def active_types():
    """The cause types the branch manager can pick, in order."""
    return list(CauseType.objects.filter(active=True).select_related("department"))


def types_on(pol):
    """The cause type is asked for in this report: switched on in its settings and the list isn't empty."""
    return bool(pol.cause_types) and CauseType.objects.filter(active=True).exists()


def goes_to(a, pol):
    """The department item `a` goes to because of its cause type, or None (routing switched off, no cause type,
    the type has no department, or the department is switched off)."""
    if not (pol.dept_routing and pol.cause_types and a.cause_type_id):
        return None
    dept = a.cause_type.department
    return dept if dept is not None and dept.active else None


def dept_people(dept, branch):
    """The active people in the jobs of `dept` who see `branch`."""
    from ..alerts import job_people
    return job_people([f"dept:{dept.pk}"], branch)
