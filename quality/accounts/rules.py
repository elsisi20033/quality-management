"""Who may manage whom: system admins are protected, and a person manages only jobs below theirs."""
from django.core.exceptions import PermissionDenied

from ..permissions import (
    FREE_CAPS,
    allowed_branches,
    can,
    caps_of,
    own_branches,
    role_of,
)


def _guard_admin(actor, target):
    """Only system admins may change a system admin's account."""
    if target is not None and role_of(target) == "admin" and role_of(actor) != "admin":
        raise PermissionDenied


def _sees_all(user):
    p = getattr(user, "profile", None)
    return can(user, "view_all") or bool(p and p.all_branches)


def _outranks(target, actor):
    """True when a non-admin actor would be changing an account with more power than their own
    (permissions they lack, or branches outside their reach): no password reset, toggle or delete then."""
    if target is None or target == actor or role_of(actor) == "admin":
        return False
    if role_of(target) == "admin" or (caps_of(target) - FREE_CAPS) - caps_of(actor):
        return True
    if _sees_all(target):
        return not _sees_all(actor)
    mine = set(allowed_branches(actor).values_list("pk", flat=True))
    return not set(own_branches(target).values_list("pk", flat=True)) <= mine
