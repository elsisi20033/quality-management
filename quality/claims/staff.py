"""Who sees a staff claim («عمالة»), besides whoever opened it and the department it was sent to: it may be about a person
by name, so seeing the branch is not enough."""
from django.db.models import Q

from .. import workflow
from ..models import ClaimPolicy
from ..permissions import allowed_branches, can, role_of


def may_see_staff(user):
    """The staff claims of the branches `user` opens claims for or approves them in (theirs, or of whoever they stand
    in for today), as a Q. The system admin sees them all."""
    if role_of(user) == "admin":
        return Q()
    jobs = ClaimPolicy.get("staff").jobs
    seen = Q(pk__in=[])
    if can(user, "claim.edit"):
        seen |= Q(branch__in=allowed_branches(user))
    for person in workflow.principals(user):
        if can(person, "claim.approve") and (not jobs or role_of(person) in jobs):
            seen |= Q(branch__in=allowed_branches(person))
    return seen
