"""Whose agreement an operations claim needs: the manager of whoever opened it, from the organisation chart."""
from django.contrib.auth import get_user_model

from .. import workflow
from ..permissions import ancestors, branch_allowed, can, role_of, roles
from ..workflow.people import other_department


def _jobs_above(claim):
    """The jobs above the opener's, nearest first. A job of another department (الجودة above مدير الفرع) isn't their
    manager: it is left out."""
    job = role_of(claim.opened_by) if claim.opened_by else None
    if job not in roles():
        return ["admin"]
    above = [code for code in ancestors(job) if not other_department(code, job)]
    return above if "admin" in above else [*above, "admin"]


def _sees(user, claim):
    return can(user, "claim.view") and branch_allowed(user, claim.branch)


def approvers(claim):
    """The nearest manager(s) above the opener who see the branch; the system admins when there is nobody else."""
    people = list(get_user_model().objects.filter(is_active=True).select_related("profile"))
    for job in _jobs_above(claim):
        here = [u for u in people if role_of(u) == job and _sees(u, claim)
                and (job == "admin" or u.pk != claim.opened_by_id)]
        if here:
            return here
    return []


def may_approve(user, claim):
    """May agree to the claim, ask for details or refuse it: any manager above the opener, or whoever stands in for
    one today («البديل»). Nobody agrees to their own claim, except a system admin."""
    if claim.state != "approve":
        return False
    if role_of(user) == "admin":
        return True
    above = _jobs_above(claim)
    return user.pk != claim.opened_by_id and any(role_of(p) in above and _sees(p, claim)
                                                 for p in workflow.principals(user))
