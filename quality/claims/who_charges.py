"""Who decides, for the quality team, which item a claim affects and who its score counts on: everyone with
«تحديد البند والتحميل في البلاغات» (on their job or their own page) who sees the branch. The first of them to act
decides, and any of them may change it until the claim is over."""
from django.contrib.auth import get_user_model
from django.db.models import Q

from .. import workflow
from ..models import Claim, ClaimSettings
from ..permissions import branch_allowed, can, role_of


def _charges(user, claim):
    return can(user, "claim.view") and can(user, "claim_charge.edit") and branch_allowed(user, claim.branch)


def chargers(claim):
    """The quality team of the claim's branch; the system admins only when there is nobody else."""
    people = list(get_user_model().objects.filter(is_active=True).select_related("profile")
                  .prefetch_related("profile__branches"))
    admins = [u for u in people if role_of(u) == "admin"]
    return [u for u in people if u not in admins and _charges(u, claim)] or admins


def chargeable(s=None):
    """The claims the quality team decides about: a department has them, they aren't over, and the score of their kind
    may move at all (settings). A staff claim never moves one."""
    s = s or ClaimSettings.get()
    kinds = [kind for kind, moves in (("maintenance", s.score_on), ("operations", s.ops_score_on)) if moves]
    if not (s.enabled and s.quality_decides):
        kinds = []
    return Claim.objects.filter(Q(kind__in=kinds), state__in=(*Claim.WITH_DEPT, "fixed"))


def waits_for_quality(claim):
    """The quality team should decide about it and hasn't yet."""
    return not claim.charge and chargeable().filter(pk=claim.pk).exists()


def may_charge(user, claim):
    """May decide now: whoever has the box, whoever stands in for one of them today («البديل»), the system admins."""
    if not chargeable().filter(pk=claim.pk).exists():
        return False
    return role_of(user) == "admin" or any(_charges(p, claim) for p in workflow.principals(user))
