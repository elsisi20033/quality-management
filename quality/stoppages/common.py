"""Shared by the parts of «توقف العمل»: which stoppages and places a person sees or may change."""
from django.db.models import Q

from ..models import Branch, Stoppage
from ..permissions import allowed_branches, can

CENTRE = "centre"   # the call centre, where a form or an address has a branch's number


def may_open(user):
    """Whether this person sees the page: the branches' stoppages or the call centre's."""
    return can(user, "stoppage.view") or can(user, "stoppage_centre.view")


def visible(user, action="view"):
    """The stoppages this person may see (or change / delete: `action`)."""
    allowed = Q(pk__in=[])   # nothing
    if can(user, f"stoppage.{action}"):
        allowed |= Q(branch__in=allowed_branches(user))
    if can(user, f"stoppage_centre.{action}"):
        allowed |= Q(branch=None)
    return Stoppage.objects.filter(allowed).select_related("branch")


def places(user, centre_name, action="view"):
    """[(what a form sends, name)]: the call centre and the branches this person may see (or write for)."""
    found = [(CENTRE, centre_name)] if can(user, f"stoppage_centre.{action}") else []
    if can(user, f"stoppage.{action}"):
        branches = allowed_branches(user, Branch.objects.filter(active=True, type="sales"))
        found += [(str(branch.pk), branch.name) for branch in branches]
    return found


def open_now(user):
    """What is stopped now, the longest first."""
    return visible(user).filter(ended_at=None).order_by("started_at", "pk")
