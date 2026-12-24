"""Who may manage whom: system admins are protected, and a person manages only jobs below theirs."""
from django.core.exceptions import PermissionDenied

from ..permissions import (
    FREE_CAPS,
    allowed_branches,
    can,
    caps_of,
    descendants,
    role_of,
    team_branches,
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
    (permissions they lack, a job above theirs, or branches outside their reach): they can't change it then."""
    if target is None or target == actor or role_of(actor) == "admin":
        return False
    if role_of(target) == "admin" or (caps_of(target) - FREE_CAPS) - caps_of(actor):
        return True
    if role_of(actor) in descendants(role_of(target)):
        return True
    if _sees_all(actor):
        return False
    if _sees_all(target):
        return True
    return not _within(allowed_branches(target), allowed_branches(actor))


def _within(branches, others):
    """Are all of `branches` among `others`?"""
    return set(branches.values_list("pk", flat=True)) <= set(others.values_list("pk", flat=True))


def job_too_strong(role, actor):
    """True when giving someone the job `role` would give them more than a non-admin actor has: a job above the
    actor's in the chart, or one whose people work in branches the actor can't see."""
    if role_of(actor) == "admin":
        return False
    if role == "admin" or role_of(actor) in descendants(role):
        return True
    return not _sees_all(actor) and not _within(team_branches(role), allowed_branches(actor))
