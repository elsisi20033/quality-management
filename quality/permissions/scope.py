"""Which branches and reports a person may see or fill in, and hiding reports not approved yet from the operations
side."""
from .caps import _report_keys, report_cap
from .roles import can, caps_of, descendants, role_of


def own_branches(user, qs=None):
    """Branches the user works in (may evaluate): ticked on their page, or all of them."""
    from ..models import Branch

    qs = Branch.objects.all() if qs is None else qs
    if not user.is_authenticated or role_of(user) is None:
        return qs.none()
    if can(user, "view_all"):
        return qs
    profile = getattr(user, "profile", None)
    if profile and profile.all_branches:
        return qs
    return qs.filter(pk__in=profile.branches.values("pk")) if profile else qs.none()


def allowed_branches(user, qs=None):
    """Branches the user may see: their own, plus those of everyone in the jobs under theirs in the chart."""
    from ..models import Branch, Profile

    qs = Branch.objects.all() if qs is None else qs
    if not user.is_authenticated or role_of(user) is None:
        return qs.none()
    if can(user, "view_all"):
        return qs
    profile = getattr(user, "profile", None)
    if profile and profile.all_branches:
        return qs
    below = descendants(role_of(user))
    if not below:
        return own_branches(user, qs)
    team = list(Profile.objects.filter(role__in=below, user__is_active=True).select_related("user"))
    if any(p.all_branches or "view_all" in caps_of(p.user) for p in team):
        return qs
    pks = set(profile.branches.values_list("pk", flat=True)) if profile else set()
    for p in team:
        pks.update(p.branches.values_list("pk", flat=True))
    return qs.filter(pk__in=pks)


def visit_authors(user):
    """Whose branch visits this user may see: None = everyone's (view_all); otherwise their own and those of
    everyone in the jobs under theirs in the chart."""
    from django.contrib.auth import get_user_model

    if can(user, "view_all"):
        return None
    if role_of(user) is None:
        return set()
    below = descendants(role_of(user))
    ids = set(get_user_model().objects.filter(profile__role__in=below).values_list("pk", flat=True)) if below else set()
    return ids | {user.pk}


def chain_kinds():
    """Report types seen by person (the branch visit and any report added that way), not by branch."""
    from ..models import report_types
    return [k for k, t in report_types().items() if t.by_chain]


def kinds_seen(user):
    """Report types this user may open (their «يشوف» box)."""
    return [k for k in _report_keys() if can(user, report_cap(k, "view"))]


def branch_kinds_seen(user):
    """Report types seen by branch (dashboard, analysis, exports) that this user may see."""
    chain = set(chain_kinds())
    return [k for k in kinds_seen(user) if k not in chain]


def scope_reports(user, qs):
    """Reports this user may open: only the types they may see; most by branch, those seen by person (branch
    visits) by their author, the managers above them in the chart and whoever sees every branch."""
    from django.db.models import Q

    chain = chain_kinds()
    seen = kinds_seen(user)
    authors = visit_authors(user)
    visits = Q(kind__in=chain) if authors is None else Q(kind__in=chain, created_by_id__in=authors)
    qs = qs.filter(kind__in=seen)
    return hide_unapproved(user, qs.filter((~Q(kind__in=chain) & Q(branch__in=allowed_branches(user))) | visits))


# a report the quality manager hasn't approved yet: waiting for approval, or sent back to its supervisor
UNAPPROVED = ("pending", "returned")


def sees_unapproved(user):
    """May see reports before their approval (and their rejections): «التقارير قبل الاعتماد», and whoever may
    approve a report seen by branch (so they can see what waits on them). Everyone else only sees a report once
    it's approved."""
    if role_of(user) == "admin" or can(user, "pending.view"):
        return True
    chain = set(chain_kinds())
    return any(can(user, report_cap(k, "approve")) for k in _report_keys() if k not in chain)


def unapproved_q(prefix=""):
    """Reports seen by branch that aren't approved yet (branch visits are approved by the author's own managers,
    so they're left alone). `prefix` e.g. "evaluation__" to filter lines."""
    from django.db.models import Q
    return Q(**{f"{prefix}status__in": UNAPPROVED}) & ~Q(**{f"{prefix}kind__in": chain_kinds()})


def hide_unapproved(user, qs, prefix=""):
    """`qs` without the reports `user` may not see yet (see sees_unapproved)."""
    return qs if sees_unapproved(user) else qs.exclude(unapproved_q(prefix))


def sees_visits(user):
    """Has a visits tab: may see a report type seen by person (the branch visit)."""
    return any(can(user, report_cap(k, "view")) for k in chain_kinds())


def can_fill(user, t):
    """`user` may fill in report type `t` (a ReportType): its «يعدّل» box."""
    if not t.active or not user.is_authenticated:
        return False
    return can(user, report_cap(t.key, "edit"))


def sees_report(user, t):
    """`user` gets a tab for report type `t` in the reports list."""
    return can(user, report_cap(t.key, "view")) or can_fill(user, t)


def sees_team_map(user):
    """The team map (supervisors' live locations)."""
    return can(user, "team_map.view")


def report_choices(user):
    """The reports this user may fill in, in tab order."""
    from ..models import report_types
    return [k for k, t in report_types().items() if can_fill(user, t)]


def branch_allowed(user, branch):
    return branch is not None and allowed_branches(user).filter(pk=branch.pk).exists()
