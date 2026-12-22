"""Whether the claims are ready to use, which claims a person sees, and what they may do with one."""
from ..models import Claim, ClaimSettings
from ..permissions import allowed_branches, branch_allowed, can


def is_ready(s=None):
    """Switched on, and the maintenance department is chosen (without it a claim has nobody to count on)."""
    s = s or ClaimSettings.get()
    return bool(s.enabled and s.department and s.department.active)


def is_missing_department():
    """Switched on, but it can't work yet because the maintenance department isn't chosen."""
    s = ClaimSettings.get()
    return s.enabled and not is_ready(s)


def visible(user):
    """The claims `user` may see: those of their branches."""
    if not can(user, "claim.view"):
        return Claim.objects.none()
    return (Claim.objects.filter(branch__in=allowed_branches(user))
            .select_related("branch", "urgency", "opened_by", "item"))


def may_open(user, branch):
    """May open a claim for `branch`, and confirm that one is fixed or not."""
    return can(user, "claim.edit") and branch_allowed(user, branch)


def may_work(user, claim):
    """May answer the claim for maintenance (its date and state)."""
    return can(user, "claim_work.edit") and branch_allowed(user, claim.branch)
