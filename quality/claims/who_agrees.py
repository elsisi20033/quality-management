"""Who may agree to an operations claim and send it to a department: as with approving a report, everyone who has the
claims' «يعتمد» box (on their job or their own page) and sees the branch. The first of them to act decides."""
from django.contrib.auth import get_user_model

from .. import workflow
from ..permissions import branch_allowed, can, role_of


def _agrees(user, claim):
    """Has the box, sees the branch, and didn't open the claim: nobody agrees to their own."""
    return (user.pk != claim.opened_by_id and can(user, "claim.view") and can(user, "claim.approve")
            and branch_allowed(user, claim.branch))


def approvers(claim):
    """Everyone who may agree to it; the system admins only when there is nobody else."""
    people = list(get_user_model().objects.filter(is_active=True).select_related("profile"))
    admins = [u for u in people if role_of(u) == "admin"]
    return [u for u in people if u not in admins and _agrees(u, claim)] or admins


def may_approve(user, claim):
    """May agree to the claim, ask for details or refuse it: whoever has the box, whoever stands in for one of them
    today («البديل»), and the system admins."""
    if claim.state != "approve":
        return False
    if role_of(user) == "admin":
        return True
    return user.pk != claim.opened_by_id and any(_agrees(p, claim) for p in workflow.principals(user))
