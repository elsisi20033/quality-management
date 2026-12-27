"""Which records (محاضر) a person may see, and locking one before changing it."""
from django.db.models import Q
from django.shortcuts import get_object_or_404

from ..models import LegalCase
from ..permissions import allowed_branches, can


def scoped(user):
    """The records this person may open: those of their branches, and the ones they recorded themselves."""
    q = Q(created_by=user)
    if can(user, "legal.view"):
        q |= Q(branch__in=allowed_branches(user))
    return LegalCase.objects.filter(q).select_related("branch", "created_by", "updated_by")


def locked(user, pk):
    """Record `pk`, locked till the transaction ends: of two people changing it at once, the second waits and sees
    what the first did."""
    return get_object_or_404(scoped(user).select_for_update(of=("self",)), pk=pk)
