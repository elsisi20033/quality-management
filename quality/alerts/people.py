"""The people of a job («role:<code>») or of a whole department («dept:<id>»), for the alerts that may be sent to
any job of the organisation chart."""


def job_choices():
    """Every working department («dept:<id>», «كل إدارة …»), then every job («role:<code>», its name)."""
    from ..permissions import department_choices, role_choices
    return department_choices() + [(f"role:{code}", name) for code, name in role_choices()]


def job_people(codes, branch=None):
    """Active people in the jobs among `codes` (other codes are left out), who see `branch` when one is given."""
    from django.contrib.auth import get_user_model

    from ..permissions import DEPT_PREFIX, allowed_branches, department_jobs
    jobs = [c[5:] for c in codes or () if c.startswith("role:")]
    for c in codes or ():   # a department = every job in it, as it is now
        if c.startswith(DEPT_PREFIX):
            jobs += department_jobs(c)
    if not jobs:
        return []
    users = get_user_model().objects.filter(is_active=True, profile__role__in=jobs).select_related("profile")
    if branch is None:
        return list(users)
    return [u for u in users if allowed_branches(u).filter(pk=branch.pk).exists()]
