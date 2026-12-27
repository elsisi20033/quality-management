"""Guarding a page with a permission (`require`), deleting, and the page a person lands on after signing in."""
from functools import wraps

from django.core.exceptions import PermissionDenied

from .caps import DEFAULT_LANDING, report_cap
from .roles import can, descendants, role_of, roles
from .scope import kinds_seen, report_choices


def require(*caps):
    """The view needs any of `caps`."""
    def deco(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not any(can(request.user, c) for c in caps):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return deco


def may_delete(user, evaluation):
    return can(user, report_cap(evaluation.kind, "delete"))


def landing(user):
    """The page this user opens on: their own choice, else their job's, else the dashboard; a page they can't open
    falls back to the dashboard."""
    profile = getattr(user, "profile", None)
    role = role_of(user)
    r = roles().get(role) if role else None
    target = (getattr(profile, "home", "") or (getattr(r, "home", "") if r else "")
              or DEFAULT_LANDING.get(role, "dashboard"))
    return target if landing_ok(user, target) else "dashboard"


def landing_ok(user, target):
    checks = {
        "dashboard": lambda: True,
        "list": lambda: bool(kinds_seen(user)),
        "entry": lambda: bool(report_choices(user)),
        "approvals": lambda: can(user, "approvals.view"),
        "plan": lambda: can(user, "plan.view"),
        "analysis": lambda: can(user, "analysis.view"),
        "team": lambda: can(user, "team.view") and bool(role_of(user) and descendants(role_of(user))),
        "suppliers": lambda: can(user, "supplier.view"),
        "complaints": lambda: can(user, "complaint.view") or can(user, "complaint.edit"),
        "legal": lambda: can(user, "legal.view") or can(user, "legal.edit"),
    }
    return target in checks and checks[target]()
